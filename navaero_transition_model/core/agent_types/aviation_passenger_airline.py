from __future__ import annotations

from typing import Any

import mesa
import pandas as pd

from navaero_transition_model.core.agent_types.base import BaseOperatorAgent
from navaero_transition_model.core.case_inputs import ScenarioTable, TechnologyCatalog
from navaero_transition_model.core.decision_logic import (
    build_aviation_passenger_decision_logic,
    clamp,
)
from navaero_transition_model.core.fleet_management import Fleet


class AviationPassengerAirlineAgent(BaseOperatorAgent):
    sector_name = "aviation"
    application_name = "passenger"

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
        self.decision_logic = build_aviation_passenger_decision_logic(self.investment_logic_name)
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
        # Cleared each real step: segment_utilization_factor is cached by
        # (segment, year), but payback/NPV projections (calc_payback_year)
        # evaluate many *future* years' worth of operation metrics using
        # THIS step's fleet composition (a deliberate "assume today's fleet
        # persists" simplification). Without clearing here, a future year
        # projected hypothetically during an earlier real step would poison
        # the cache for when the simulation actually reaches that year with
        # its real, by-then-evolved fleet -- confirmed to cause every
        # scenario's simulated energy to silently converge to the same
        # value by ~2045, instead of tracking each scenario's own demand.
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

    def candidate_technology_rows(self, aircraft: pd.Series) -> pd.DataFrame:
        current_row = self.technology_row(str(aircraft["current_technology"]))
        required_stage_length = self.fleet.mean_stage_length_km_for(aircraft, current_row)
        return self.technology_catalog.candidates_for_operation(
            segment=str(aircraft.get("segment", "")),
            minimum_trip_length_km=required_stage_length,
        )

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
            operation_metrics_fn=lambda aircraft, technology_row, target_year, ets_balance: (
                self.decision_logic.annual_operation_metrics(
                    self,
                    aircraft,
                    technology_row,
                    target_year,
                    ets_balance,
                )
            ),
            starting_ets_allowance=starting_ets_allowance,
            excluded_indices=excluded_indices,
        )

    def effective_load_factor(
        self,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        economy_occupancy = self.scenario_value(
            "economy_occupancy",
            year,
            operator_name=self.operator_name,
            default=0.0,
        )
        business_occupancy = self.scenario_value(
            "business_occupancy",
            year,
            operator_name=self.operator_name,
            default=0.0,
        )
        first_occupancy = self.scenario_value(
            "first_occupancy",
            year,
            operator_name=self.operator_name,
            default=0.0,
        )

        total_seats = max(
            float(technology_row["economy_seats"])
            + float(technology_row["business_seats"])
            + float(technology_row["first_class_seats"]),
            1.0,
        )
        occupied_seats = (
            float(technology_row["economy_seats"]) * float(economy_occupancy)
            + float(technology_row["business_seats"]) * float(business_occupancy)
            + float(technology_row["first_class_seats"]) * float(first_occupancy)
        )
        return clamp(occupied_seats / total_seats)

    def aircraft_passenger_km_capacity(
        self,
        aircraft: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        active_status = str(aircraft.get("status", "")).strip().lower()
        if active_status == "parked":
            return 0.0

        total_seats = (
            float(technology_row["economy_seats"])
            + float(technology_row["business_seats"])
            + float(technology_row["first_class_seats"])
        )
        annual_distance = self.fleet.annual_distance_km_for(aircraft, technology_row)
        load_factor = self.effective_load_factor(technology_row, year)
        return total_seats * annual_distance * load_factor

    def segment_passenger_km_capacity(self, segment: str, year: int) -> float:
        segment_rows = self.fleet.frame.loc[self.fleet.frame["segment"] == segment]
        total_capacity = 0.0
        for _, aircraft in segment_rows.iterrows():
            technology_row = self.technology_row(
                technology_name=str(aircraft["current_technology"]),
            )
            total_capacity += self.aircraft_passenger_km_capacity(
                aircraft,
                technology_row,
                year,
            )
        return total_capacity

    def allocated_passenger_km(self, segment: str, year: int) -> float:
        passenger_km_demand = self.scenario_value(
            "passenger_km_demand",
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
        return float(passenger_km_demand) * float(operator_market_share)

    def segment_utilization_factor(self, segment: str, year: int) -> float:
        """How much of this operator's existing fleet's real,
        full-utilization capacity this year's exogenous scenario demand
        actually calls for, in this segment -- capped at 1.0.

        Rationale: previously, `allocated_passenger_km` (exogenous demand)
        only ever decided *whether new aircraft get added*
        (`_add_growth_assets`, triggered when demand exceeds capacity) --
        it never affected how much the EXISTING fleet flies. Every
        aircraft always flew its fixed, real `annual_distance_km_base`
        every year regardless of whether scenario demand was rising or
        falling, which decoupled simulated energy/cost/emissions entirely
        from the demand scenario (confirmed directly: total aviation
        passenger energy demand came out byte-identical across all 8
        scenarios, even though allocated demand differs by up to ~19%
        across those same scenarios).

        This scales each aircraft's annual distance flown -- and hence its
        energy, cost, emissions and revenue -- by the ratio of actual
        allocated demand to what the existing fleet could supply at its
        real, full base-year utilization rate ("reference capacity",
        computed via the unchanged `segment_passenger_km_capacity`, so the
        fleet growth trigger itself -- demand vs. that same reference
        capacity -- behaves exactly as before).

        Capped at 1.0, never scaled up: demand exceeding full-utilization
        capacity is met by growing the fleet, not by flying existing
        aircraft beyond their real operational envelope. Not floored: if
        a scenario's demand falls far below capacity, this factor is
        allowed to fall correspondingly low -- an arbitrary minimum-
        utilization floor would not be grounded in any real data this
        project has.

        Cached per (segment, year, active pathway), since demand differs by
        pathway: this is called once per candidate
        technology per aircraft per scenario context in the ambiguity-aware
        decision logic (see _select_loss_law_robust_asset), and
        segment_passenger_km_capacity itself is an O(fleet size) scan --
        without caching this became an O(fleet^2) hot path that was
        confirmed to blow up runtime by 2+ orders of magnitude on the
        maritime cargo sector (same mechanism, larger fleet + more
        candidates), so this cache is required for correctness of runtime,
        not just a speed nicety.
        """
        cache: dict[tuple[str, int, str | None], float] = self.__dict__.setdefault(
            "_utilization_factor_cache", {},
        )
        key = (segment, year, self._active_decision_scenario_id)
        if key in cache:
            return cache[key]
        reference_capacity = self.segment_passenger_km_capacity(segment, year)
        if reference_capacity <= 0.0:
            value = 1.0
        else:
            demand = self.allocated_passenger_km(segment, year)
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

    def apply_technology_to_aircraft(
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

    def continue_aircraft_operation(self, row_index: int, evaluation, year: int) -> None:
        self.fleet.continue_operation(row_index, evaluation, year=year)
        self.remaining_ets_allowance = evaluation.remaining_ets_allowance

    def refresh_summary(self) -> None:
        current_rows = self.fleet.technology_rows()

        conventional = 0
        alternative = 0
        for technology_row in current_rows:
            if self.technology_catalog.is_conventional_row(technology_row):
                conventional += 1
            else:
                alternative += 1

        self.conventional_assets = float(conventional)
        self.alternative_assets = float(alternative)
        self.infrastructure_readiness = self.environment_signal.infrastructure_readiness
        self.mandate_share = float(self.model.current_policy_signal.aviation.adoption_mandate)
        self.policy_support = clamp(
            0.55 * float(self.model.current_policy_signal.aviation.clean_fuel_subsidy)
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
