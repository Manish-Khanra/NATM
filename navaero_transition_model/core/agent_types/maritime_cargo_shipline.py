from __future__ import annotations

from typing import Any

import mesa
import pandas as pd

from navaero_transition_model.core.agent_types.base import BaseOperatorAgent
from navaero_transition_model.core.case_inputs import ScenarioTable, TechnologyCatalog
from navaero_transition_model.core.decision_logic import (
    build_maritime_cargo_decision_logic,
    clamp,
)
from navaero_transition_model.core.fleet_management import Fleet


class MaritimeCargoShiplineAgent(BaseOperatorAgent):
    sector_name = "maritime"
    application_name = "cargo"

    def __init__(
        self,
        model: mesa.Model,
        *,
        operator_name: str,
        operator_country: str,
        fleet_frame: pd.DataFrame,
        technology_catalog: TechnologyCatalog,
        scenario_table: ScenarioTable,
    ) -> None:
        super().__init__(
            model,
            operator_name=operator_name,
            operator_country=operator_country,
        )
        self.technology_catalog = technology_catalog
        self.scenario_table = scenario_table
        self.operator_economic_weight = self._fleet_value(
            fleet_frame,
            "operator_economic_weight",
            default=0.65,
        )
        self.operator_environmental_weight = self._fleet_value(
            fleet_frame,
            "operator_environmental_weight",
            default=0.35,
        )
        self.free_ets_allocation = self._fleet_value(
            fleet_frame,
            "free_ets_allocation",
            default=0.0,
        )
        self.peer_influence = self._fleet_value(
            fleet_frame,
            "peer_influence",
            default=0.0,
        )
        self.investment_logic_name = self._fleet_text_value(
            fleet_frame,
            "investment_logic",
            default="legacy_weighted_utility",
        )
        self.decision_attitude = self._fleet_text_value(
            fleet_frame,
            "decision_attitude",
            default="risk_neutral",
        )
        self.decision_mode = self._fleet_text_value(
            fleet_frame,
            "decision_mode",
            default="",
        )
        self.decision_logic = build_maritime_cargo_decision_logic(self.investment_logic_name)
        self.remaining_ets_allowance = 0.0
        self.technology_investment_cost: dict[tuple[int, str], float] = {}
        self.fleet = Fleet(
            fleet_frame,
            technology_catalog=self.technology_catalog,
            start_year=self.model.scenario.start_year,
        )
        self.update_existing_fleet(self.current_year)
        self.refresh_summary()

    def step(self) -> None:
        year = self.current_year
        # Cleared each real step -- see AviationPassengerAirlineAgent.step
        # for why: without this, payback/NPV projections into future years
        # (calc_payback_year) poison the utilization cache for when the
        # simulation actually reaches those years with its real fleet.
        self.__dict__.pop("_utilization_factor_cache", None)
        self.decision_logic.step(self, year)
        self.refresh_summary()

    def _fleet_value(
        self,
        fleet_frame: pd.DataFrame,
        column: str,
        *,
        default: float,
    ) -> float:
        if column not in fleet_frame.columns:
            return default
        series = fleet_frame[column].dropna()
        if series.empty:
            return default
        return float(series.iloc[0])

    def _fleet_text_value(
        self,
        fleet_frame: pd.DataFrame,
        column: str,
        *,
        default: str,
    ) -> str:
        if column not in fleet_frame.columns:
            return default
        series = fleet_frame[column].dropna()
        if series.empty:
            return default
        value = str(series.iloc[0]).strip()
        return value or default

    def technology_row(self, technology_name: str, segment: str | None = None) -> pd.Series:
        del segment
        return self.technology_catalog.row_for(technology_name)

    def candidate_technology_rows(self, vessel: pd.Series) -> pd.DataFrame:
        current_row = self.technology_row(str(vessel["current_technology"]))
        required_stage_length = self.fleet.mean_stage_length_km_for(vessel, current_row)
        candidates = self.technology_catalog.candidates_for_operation(
            segment=str(vessel.get("segment", "")),
        )
        # Fuel-burning ships carry enough fuel for any recorded voyage, so the
        # catalogue trip length only limits battery and hydrogen ships.
        range_limited = candidates["primary_energy_carrier"].isin(["electricity", "hydrogen"])
        too_short = candidates["trip_length_km"].astype(float) < float(required_stage_length)
        return candidates.loc[~(range_limited & too_short)].copy()

    def scenario_value(
        self,
        variable_name: str,
        year: int,
        *,
        scenario_id: str | None = None,
        default: float | None = None,
        **scope: str,
    ) -> float | None:
        active_scenario = scenario_id or self._active_decision_scenario_id
        return self.scenario_table.value(
            variable_name,
            year,
            scenario_id=active_scenario,
            default=default,
            **scope,
        )

    def update_existing_fleet(
        self,
        year: int,
        *,
        excluded_indices: set[int] | None = None,
    ) -> None:
        starting_ets_allowance = self.decision_logic.yearly_ets_allowance(self, year)
        self.remaining_ets_allowance = self.fleet.update_operation_metrics(
            year=year,
            operation_metrics_fn=lambda vessel, technology_row, target_year, ets_balance: (
                self.decision_logic.annual_operation_metrics(
                    self,
                    vessel,
                    technology_row,
                    target_year,
                    ets_balance,
                )
            ),
            starting_ets_allowance=starting_ets_allowance,
            excluded_indices=excluded_indices,
        )

    def effective_cargo_load_factor(self, year: int) -> float:
        load_factor = self.scenario_value(
            "load_factor",
            year,
            operator_name=self.operator_name,
            default=0.0,
        )
        return clamp(float(load_factor or 0.0))

    def cargo_capacity_tonnes(
        self, technology_row: pd.Series, vessel: pd.Series | None = None,
    ) -> float:
        if vessel is not None:
            deadweight = pd.to_numeric(vessel.get("deadweight_tonnes", pd.NA), errors="coerce")
            if pd.notna(deadweight):
                reference = self.technology_row(f"marine_diesel_{vessel['segment']}")
                return float(deadweight) * (
                    self.cargo_capacity_tonnes(technology_row)
                    / self.cargo_capacity_tonnes(reference)
                )
        gross_tonnage = float(technology_row.get("gross_tonnage", 0.0) or 0.0)
        net_tonnage_share = float(technology_row.get("net_tonnage_share", 0.0) or 0.0)
        max_tanker_size = float(technology_row.get("max_tanker_size_tonnes", 0.0) or 0.0)
        payload_capacity_kg = float(technology_row.get("payload_capacity_kg", 0.0) or 0.0)

        if gross_tonnage > 0.0 and net_tonnage_share > 0.0:
            return gross_tonnage * net_tonnage_share
        if max_tanker_size > 0.0:
            return max_tanker_size
        return payload_capacity_kg / 1000.0

    def vessel_freight_tonne_km_capacity(
        self,
        vessel: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        active_status = str(vessel.get("status", "")).strip().lower()
        if active_status == "parked":
            return 0.0

        cargo_capacity_tonnes = self.cargo_capacity_tonnes(technology_row, vessel)
        # Real per-vessel annual distance (EU MRV + GFW AIS derived, merged
        # into annual_distance_km_base) when available for this vessel,
        # falling back to the catalog-only estimate otherwise -- the same
        # precedence aviation already uses via this same shared helper.
        # trip_length_km * trip_days_per_year alone previously overstated
        # annual distance by up to ~36x for a real vessel checked against its
        # actual MRV-reported distance: trip_days_per_year is a duration
        # ("days at sea"), not a trip count, so multiplying it directly by a
        # one-way trip length implied sailing that trip length once per day.
        annual_distance_km = self.fleet.annual_distance_km_for(vessel, technology_row)
        load_factor = self.effective_cargo_load_factor(year)
        return cargo_capacity_tonnes * annual_distance_km * load_factor

    def segment_freight_tonne_km_capacity(self, segment: str, year: int) -> float:
        segment_rows = self.fleet.frame.loc[self.fleet.frame["segment"] == segment]
        total_capacity = 0.0
        for _, vessel in segment_rows.iterrows():
            technology_row = self.technology_row(
                technology_name=str(vessel["current_technology"]),
            )
            total_capacity += self.vessel_freight_tonne_km_capacity(
                vessel,
                technology_row,
                year,
            )
        return total_capacity

    def allocated_freight_tonne_km(self, segment: str, year: int) -> float:
        freight_tonne_km_demand = self.scenario_value(
            "freight_tonne_km_demand",
            year,
            country=self.operator_country,
            segment=segment,
            default=0.0,
        )
        operator_market_share = self.scenario_value(
            "operator_market_share",
            year,
            country=self.operator_country,
            operator_name=self.operator_name,
            segment=segment,
            default=0.0,
        )
        return float(freight_tonne_km_demand) * float(operator_market_share)

    def segment_utilization_factor(self, segment: str, year: int) -> float:
        """Ratio of this operator's exogenous allocated demand to its
        existing fleet's full-utilization capacity for this segment/year,
        capped at 1.0. Same mechanism and rationale as
        AviationPassengerAirlineAgent.segment_utilization_factor -- see
        that docstring. Growth-trigger capacity (`segment_freight_tonne_km_capacity`)
        is unchanged; only actual sailed distance (energy/cost/emissions/
        revenue) is scaled by this factor.

        Cached per (segment, year, active pathway), since demand differs by
        pathway -- see AviationPassengerAirlineAgent's
        docstring for why this cache is required, not optional: uncached,
        this was confirmed to blow up a single-case run from ~1-2 minutes
        to 128+ CPU-minutes with no end in sight (maritime's larger fleet,
        more candidate technologies, and 6-scenario ambiguity-aware
        evaluation all multiply the same O(fleet^2) hot path).
        """
        cache: dict[tuple[str, int, str | None], float] = self.__dict__.setdefault(
            "_utilization_factor_cache", {},
        )
        key = (segment, year, self._active_decision_scenario_id)
        if key in cache:
            return cache[key]
        reference_capacity = self.segment_freight_tonne_km_capacity(segment, year)
        if reference_capacity <= 0.0:
            value = 1.0
        else:
            demand = self.allocated_freight_tonne_km(segment, year)
            value = min(1.0, max(0.0, float(demand) / float(reference_capacity)))
        cache[key] = value
        return value

    def planned_delivery_rows(self, segment: str, year: int) -> pd.DataFrame:
        return self.scenario_table.matching_rows(
            "planned_delivery_count",
            year,
            country=self.operator_country,
            operator_name=self.operator_name,
            segment=segment,
        )

    def segment_template(self, segment: str) -> pd.Series | None:
        segment_rows = self.fleet.frame.loc[self.fleet.frame["segment"] == segment]
        if segment_rows.empty:
            return None

        active_rows = segment_rows.loc[
            segment_rows["status"].astype(str).str.strip().str.lower() == "active"
        ]
        if not active_rows.empty:
            return self.fleet.representative_row(active_rows)
        return self.fleet.representative_row(segment_rows)

    def apply_technology_to_vessel(
        self,
        row_index: int,
        technology_row: pd.Series,
        evaluation,
        year: int,
        *,
        action: str = "invest",
    ) -> None:
        self.fleet.apply_technology(
            row_index,
            technology_row,
            evaluation,
            year=year,
            action=action,
        )
        self.remaining_ets_allowance = evaluation.remaining_ets_allowance
        self.technology_investment_cost[(year, str(technology_row["technology_name"]))] = float(
            technology_row["capex_eur"],
        )

    def continue_vessel_operation(self, row_index: int, evaluation, year: int) -> None:
        self.fleet.continue_operation(row_index, evaluation, year=year)
        self.remaining_ets_allowance = evaluation.remaining_ets_allowance

    def refresh_summary(self) -> None:
        current_rows = self.fleet.technology_rows()

        conventional = 0
        alternative = 0
        for technology_row in current_rows:
            is_conventional = self.technology_catalog.is_conventional_row(technology_row)
            if is_conventional:
                conventional += 1
            else:
                alternative += 1

        self.conventional_assets = float(conventional)
        self.alternative_assets = float(alternative)
        self.infrastructure_readiness = self.environment_signal.infrastructure_readiness
        self.mandate_share = float(self.model.current_policy_signal.maritime.adoption_mandate)
        self.policy_support = clamp(
            0.55 * float(self.model.current_policy_signal.maritime.clean_fuel_subsidy)
            + 0.45 * self.mandate_share,
        )

        operating_costs = self.fleet.frame.get("effective_operating_cost", pd.Series(dtype=float))
        average_cost = float(operating_costs.mean()) if not operating_costs.empty else 0.0

        self.effective_conventional_cost = average_cost
        self.effective_alternative_cost = average_cost * max(1.0 - self.alternative_share, 0.5)
        self.transition_pressure = clamp(
            0.45 * self.alternative_share
            + 0.20 * self.infrastructure_readiness
            + 0.20 * self.policy_support
            + 0.15 * self.environment_signal.policy_alignment,
        )

    def fleet_snapshot(self, year: int | None = None) -> pd.DataFrame:
        snapshot_year = self.current_year if year is None else year
        return self.fleet.snapshot(
            year=snapshot_year,
            sector_name=self.sector_name,
            application_name=self.application_name,
            operator_name=self.operator_name,
            operator_country=self.operator_country,
            investment_logic=self.investment_logic_name,
            decision_attitude=self.decision_attitude,
            decision_mode=self.decision_mode,
        )

    def get_output_metadata(self) -> dict[str, Any]:
        metadata = super().get_output_metadata()
        metadata["investment_logic"] = self.investment_logic_name
        metadata["decision_attitude"] = self.decision_attitude
        metadata["decision_mode"] = self.decision_mode
        return metadata
