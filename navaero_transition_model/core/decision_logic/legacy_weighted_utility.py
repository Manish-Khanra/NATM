from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

from navaero_transition_model.core.decision_logic.base import (
    ship_capex,
    AviationCargoDecisionLogic,
    AviationPassengerDecisionLogic,
    CandidateEvaluation,
    MaritimeCargoDecisionLogic,
    MaritimePassengerDecisionLogic,
    OperationMetrics,
    clamp,
    clean_scope_value,
    is_clean_primary_fuel,
    is_ets_zero_rated_primary,
    is_ets_zero_rated_secondary,
)
from navaero_transition_model.core.decision_logic.scorer import NATMDecisionScorer

if TYPE_CHECKING:
    from navaero_transition_model.core.agent_types.aviation_cargo_airline import (
        AviationCargoAirlineAgent,
    )
    from navaero_transition_model.core.agent_types.aviation_passenger_airline import (
        AviationPassengerAirlineAgent,
    )
    from navaero_transition_model.core.agent_types.maritime_cargo_shipline import (
        MaritimeCargoShiplineAgent,
    )
    from navaero_transition_model.core.agent_types.maritime_passenger_shipline import (
        MaritimePassengerShiplineAgent,
    )


AVERAGE_PASSENGER_WEIGHT_KG = 100.0


def _esaf_blend(
    agent,
    year: int,
    technology_row: pd.Series,
    total_energy: float,
    secondary_share: float,
    clean_fuel_subsidy: float,
) -> tuple[float, float, float]:
    """ReFuelEU Aviation Art. 5 synthetic-fuel (e-SAF / RFNBO) sub-mandate.

    A binding share of jet-fuel energy must be supplied as e-kerosene. That share
    (``saf_mandate`` for carrier ``e_kerosene``/``ptl``, already floored to the
    ReFuelEU schedule in the scenario) is carved from the fossil-kerosene portion
    of any kerosene-burning aircraft; the bio-SAF (HEFA) secondary blend is left
    untouched. e-kerosene is ETS zero-rated, so it adds to reported emissions and
    to fuel cost but not to the ETS-chargeable base.

    Returns ``(esaf_energy, esaf_energy_cost, esaf_reported_emission)``.
    """
    if clean_scope_value(technology_row["primary_energy_carrier"]) != "kerosene":
        return 0.0, 0.0, 0.0
    # Read under the active pathway: the belief pathway while an investment is
    # scored (its e-SAF share belongs with its bio-SAF share and prices), the
    # realized world for the operation that is recorded.
    mandate = agent.scenario_value(
        "saf_mandate",
        year,
        secondary_energy_carrier="e_kerosene",
        saf_pathway="ptl",
    )
    share = clamp(float(mandate)) if mandate is not None else 0.0
    # e-kerosene can only displace the fossil kerosene left after the HEFA blend.
    share = min(share, max(1.0 - secondary_share, 0.0))
    if share <= 0.0:
        return 0.0, 0.0, 0.0
    esaf_energy = total_energy * share
    price = agent.scenario_value(
        "secondary_energy_price",
        year,
        country=agent.operator_country,
        secondary_energy_carrier="e_kerosene",
        saf_pathway="ptl",
        default=0.0,
    )
    price = float(price) * (1.0 - clean_fuel_subsidy)  # e-kerosene is a clean fuel
    emission_factor = agent.technology_catalog.secondary_emission_factor_for("e_kerosene") or 0.0
    return esaf_energy, esaf_energy * price, esaf_energy * emission_factor


def _refueleu_saf_topup(
    agent,
    year: int,
    technology_row: pd.Series,
    total_energy: float,
    secondary_share: float,
    esaf_energy: float,
    clean_fuel_subsidy: float,
) -> tuple[float, float, float]:
    """Bio-SAF an aircraft must add to reach the ReFuelEU total SAF minimum.

    ``refueleu_saf_minimum`` (Reg. (EU) 2023/2405, Annex I) covers bio-SAF and
    e-kerosene together. Whatever the aircraft's own SAF blend and the e-SAF
    sub-mandate leave open is supplied as HEFA, taken from the fossil kerosene.
    HEFA is ETS zero-rated: it adds to reported emissions and fuel cost only.

    Returns ``(saf_energy, saf_energy_cost, saf_reported_emission)``.
    """
    if clean_scope_value(technology_row["primary_energy_carrier"]) != "kerosene":
        return 0.0, 0.0, 0.0
    minimum = agent.scenario_value("refueleu_saf_minimum", year, default=None)
    if minimum is None or total_energy <= 0.0:
        return 0.0, 0.0, 0.0
    delivered = total_energy * secondary_share + esaf_energy
    energy = max(clamp(float(minimum)) * total_energy - delivered, 0.0)
    if energy <= 0.0:
        return 0.0, 0.0, 0.0
    price = agent.scenario_value(
        "secondary_energy_price",
        year,
        country=agent.operator_country,
        secondary_energy_carrier="saf",
        saf_pathway="hefa",
        default=None,
    )
    emission_factor = agent.technology_catalog.secondary_emission_factor_for("saf")
    if price is None or emission_factor is None:
        raise ValueError("refueleu_saf_minimum needs a HEFA price and emission factor.")
    price = float(price) * (1.0 - clean_fuel_subsidy)
    return energy, energy * price, energy * emission_factor


# FuelEU Maritime well-to-wake intensities in gCO2e/MJ (Annex II defaults: LFO,
# LNG diesel dual-fuel slow speed; waste-cooking-oil biodiesel, RED II Annex V;
# e-fuels for the synthetic and hydrogen-based carriers).
FUELEU_WTW = {
    "marine_diesel": 91.39,
    "lng": 76.08,
    "methanol": 12.95,
    "ammonia": 12.95,
    "hydrogen": 10.0,
    "electricity": 0.0,
    "biofuel": 16.38,
}
BIOFUEL_LIFECYCLE_KG_PER_KWH = 0.0536


class LegacyWeightedUtilityLogic(NATMDecisionScorer, AviationPassengerDecisionLogic):
    name = "legacy_weighted_utility"

    def current_carbon_price(self, agent: AviationPassengerAirlineAgent, year: int) -> float:
        scenario_price = agent.scenario_value("carbon_price", year)
        if scenario_price is None:
            return float(agent.model.current_policy_signal.carbon_price)
        # Per-pathway carbon: the active decision scenario's price is authoritative
        # (model-level carbon is the realized-world value, used only as the None fallback above).
        return float(scenario_price)

    def current_mandate_share(
        self,
        agent: AviationPassengerAirlineAgent,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        scenario_value = agent.scenario_value(
            "saf_mandate",
            year,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        policy_mandate = float(agent.model.current_policy_signal.aviation.adoption_mandate)
        if scenario_value is None:
            return policy_mandate
        return clamp(max(float(scenario_value), policy_mandate))

    def current_clean_fuel_subsidy(self, agent: AviationPassengerAirlineAgent) -> float:
        return float(agent.model.current_policy_signal.aviation.clean_fuel_subsidy)

    def effective_secondary_share(
        self,
        agent: AviationPassengerAirlineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        technology_name = clean_scope_value(technology_row["technology_name"])
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        max_share = float(technology_row["maximum_secondary_energy_share"])
        scenario_cap = agent.scenario_value(
            "maximum_secondary_energy_share",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_cap is not None:
            max_share = clamp(float(scenario_cap))
        cap_active = agent.scenario_value(
            "secondary_energy_cap_active",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
            default=1.0 if max_share > 0.0 else 0.0,
        )
        if not bool(cap_active):
            return 0.0
        if max_share <= 0:
            return 0.0
        if int(technology_row["drop_in_fuel"]) == 1:
            mandate_active = agent.scenario_value(
                "drop_in_mandate_active",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
            if not bool(mandate_active):
                return 0.0
            return min(max_share, self.current_mandate_share(agent, technology_row, year))
        return max_share

    def annual_operation_metrics(
        self,
        agent: AviationPassengerAirlineAgent,
        aircraft: pd.Series,
        technology_row: pd.Series,
        year: int,
        free_ets_balance: float | None = None,
    ) -> OperationMetrics:
        kilometer_per_kwh = max(float(technology_row["kilometer_per_kwh"]), 1e-6)
        operation_segment = clean_scope_value(aircraft["segment"])
        utilization_factor = agent.segment_utilization_factor(operation_segment, year)
        total_distance = (
            agent.fleet.annual_distance_km_for(aircraft, technology_row) * utilization_factor
        )
        total_energy = total_distance / kilometer_per_kwh

        secondary_share = self.effective_secondary_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )
        primary_energy_quantity = total_energy * (1.0 - secondary_share)
        secondary_energy_quantity = total_energy * secondary_share

        primary_price = agent.scenario_value(
            "primary_energy_price",
            year,
            country=agent.operator_country,
            primary_energy_carrier=clean_scope_value(technology_row["primary_energy_carrier"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=0.0,
        )
        secondary_price = agent.scenario_value(
            "secondary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=0.0,
        )
        carbon_price = self.current_carbon_price(agent, year)
        clean_fuel_subsidy = self.current_clean_fuel_subsidy(agent)
        is_alternative = not agent.technology_catalog.is_conventional_row(technology_row)
        if is_alternative and secondary_energy_quantity > 0.0:
            secondary_price = float(secondary_price) * (1.0 - clean_fuel_subsidy)
        elif is_alternative and is_clean_primary_fuel(technology_row):
            primary_price = float(primary_price) * (1.0 - clean_fuel_subsidy)

        esaf_energy_quantity, esaf_energy_cost, esaf_emission = _esaf_blend(
            agent, year, technology_row, total_energy, secondary_share, clean_fuel_subsidy
        )
        refueleu_saf, refueleu_saf_cost, refueleu_saf_emission = _refueleu_saf_topup(
            agent,
            year,
            technology_row,
            total_energy,
            secondary_share,
            esaf_energy_quantity,
            clean_fuel_subsidy,
        )
        primary_energy_quantity = max(
            primary_energy_quantity - esaf_energy_quantity - refueleu_saf, 0.0
        )
        primary_emission = primary_energy_quantity * float(
            technology_row["primary_energy_emission_factor"],
        )
        secondary_emission = secondary_energy_quantity * float(
            technology_row["secondary_energy_emission_factor"]
        )
        total_emission = (
            primary_emission + secondary_emission + esaf_emission + refueleu_saf_emission
        )
        # EU ETS zero-rates a compliant fuel's biomass/RFNBO share (SAF,
        # e-kerosene, renewable hydrogen) for allowance-surrender purposes,
        # even though its true lifecycle emissions are nonzero. total_emission
        # (used for reporting) stays the real figure; only the ETS-chargeable
        # base excludes whichever carrier(s) -- primary and/or secondary --
        # are zero-rated. The e-SAF blend (e-kerosene) is ETS zero-rated, so it
        # adds to total_emission but never to ets_relevant_emission.
        ets_relevant_emission = 0.0
        if not is_ets_zero_rated_primary(technology_row):
            ets_relevant_emission += primary_emission
        if not is_ets_zero_rated_secondary(technology_row):
            ets_relevant_emission += secondary_emission

        if free_ets_balance is None:
            remaining_ets_allowance = self.yearly_ets_allowance(agent, year)
        else:
            remaining_ets_allowance = max(float(free_ets_balance), 0.0)
        covered_emission = min(remaining_ets_allowance, ets_relevant_emission)
        chargeable_emission = max(ets_relevant_emission - covered_emission, 0.0)
        remaining_ets_allowance = max(remaining_ets_allowance - ets_relevant_emission, 0.0)
        energy_cost = primary_energy_quantity * float(
            primary_price
        ) + secondary_energy_quantity * float(secondary_price) + esaf_energy_cost + refueleu_saf_cost
        # carbon_price is EUR/tonne CO2 (scenario unit: eur_per_tco2), but
        # chargeable_emission is kg CO2 (emission factors are kg CO2/kWh --
        # e.g. kerosene's 0.2636 matches the real ~3.15 kgCO2/kg fuel figure
        # at ~12 kWh/kg). Convert kg -> tonnes before pricing; multiplying
        # kg directly by a EUR/tonne price overstated emission cost 1000x.
        emission_cost = (chargeable_emission / 1000.0) * carbon_price
        return OperationMetrics(
            total_cost=energy_cost + emission_cost,
            total_emission=total_emission,
            primary_energy_quantity=primary_energy_quantity,
            secondary_energy_quantity=secondary_energy_quantity,
            chargeable_emission=chargeable_emission,
            remaining_ets_allowance=remaining_ets_allowance,
            esaf_energy_quantity=esaf_energy_quantity,
            refueleu_saf_quantity=refueleu_saf,
        )

    def yearly_ets_allowance(self, agent: AviationPassengerAirlineAgent, year: int) -> float:
        allocation_factor = agent.scenario_value(
            "ets_allocation_factor",
            year,
            operator_name=agent.operator_name,
            default=1.0,
        )
        return agent.free_ets_allocation * max(1.0 - float(allocation_factor), 0.0)

    def annual_revenue(
        self,
        agent: AviationPassengerAirlineAgent,
        aircraft: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        operation_segment = clean_scope_value(aircraft["segment"])
        utilization_factor = agent.segment_utilization_factor(operation_segment, year)
        annual_distance = (
            agent.fleet.annual_distance_km_for(aircraft, technology_row) * utilization_factor
        )
        annual_flights = agent.fleet.annual_flights_for(aircraft, technology_row) * utilization_factor
        economy_occupancy = agent.scenario_value(
            "economy_occupancy",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        business_occupancy = agent.scenario_value(
            "business_occupancy",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        first_occupancy = agent.scenario_value(
            "first_occupancy",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        economy_income = agent.scenario_value(
            "economy_income",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        business_income = agent.scenario_value(
            "business_income",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        first_income = agent.scenario_value(
            "first_income",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        freight_rate = agent.scenario_value(
            "freight_rate",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )

        economy_revenue = (
            float(technology_row["economy_seats"])
            * float(economy_occupancy)
            * annual_distance
            * float(economy_income)
            / 100.0
        )
        business_revenue = (
            float(technology_row["business_seats"])
            * float(business_occupancy)
            * annual_distance
            * float(business_income)
            / 100.0
        )
        first_revenue = (
            float(technology_row["first_class_seats"])
            * float(first_occupancy)
            * annual_distance
            * float(first_income)
            / 100.0
        )

        passenger_mass = (
            float(technology_row["economy_seats"]) * float(economy_occupancy)
            + float(technology_row["business_seats"]) * float(business_occupancy)
            + float(technology_row["first_class_seats"]) * float(first_occupancy)
        ) * AVERAGE_PASSENGER_WEIGHT_KG
        spare_cargo_mass = max(
            float(technology_row["mtow"]) - float(technology_row["oew"]) - passenger_mass,
            0.0,
        )
        cargo_revenue = (spare_cargo_mass / 1000.0) * float(freight_rate) * annual_flights
        return economy_revenue + business_revenue + first_revenue + cargo_revenue

    def partial_environmental_utility(self, value: float, thresholds: tuple[float, ...]) -> float:
        if value <= 0.0:
            return 1.0
        if value <= thresholds[0]:
            return 0.9
        if value <= thresholds[1]:
            return 0.6
        if value <= thresholds[2]:
            return 0.4
        if value <= thresholds[3]:
            return 0.2
        return 0.0

    def environmental_utility(self, technology_row: pd.Series) -> float:
        # Thresholds are real-EDB-calibrated: base = max(real conventional
        # aircraft's ICAO/EASA-certified value across the installed fleet) / 4,
        # same linear-quartile structure as the original (arbitrary) constants
        # they replace. See data/archive/registration_matching/
        # fix_aviation_emission_factors.py for the derivation.
        hc = self.partial_environmental_utility(
            float(technology_row["hydrocarbon_factor"]),
            (1.45, 2.89, 4.33, 5.78),
        )
        co = self.partial_environmental_utility(
            float(technology_row["carbon_monoxide_factor"]),
            (11.72, 23.44, 35.16, 46.88),
        )
        nox = self.partial_environmental_utility(
            float(technology_row["nitrogen_oxide_factor"]),
            (17.33, 34.66, 51.98, 69.31),
        )
        smoke = self.partial_environmental_utility(
            float(technology_row["smoke_number_factor"]),
            (2.51, 5.01, 7.52, 10.03),
        )
        co2_primary = 1.0 if float(technology_row["primary_energy_emission_factor"]) == 0.0 else 0.0
        co2_secondary = (
            1.0 if float(technology_row["secondary_energy_emission_factor"]) == 0.0 else 0.0
        )
        return (
            0.10 * hc + 0.10 * co + 0.10 * nox + 0.10 * smoke + 0.30 * (co2_primary + co2_secondary)
        )

    def is_candidate_available(
        self,
        agent: AviationPassengerAirlineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> bool:
        technology_name = clean_scope_value(technology_row["technology_name"])
        segment = clean_scope_value(operation_segment)
        service_entry_year = technology_row.get("service_entry_year")
        if pd.notna(service_entry_year) and str(service_entry_year).strip() != "":
            if year < int(float(service_entry_year)):
                return False
        technology_flag = agent.scenario_value(
            "technology_availability",
            year,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        infrastructure_flag = agent.scenario_value(
            "infrastructure_availability",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        saf_pathway = clean_scope_value(technology_row["saf_pathway"])
        secondary_energy_carrier = clean_scope_value(technology_row["secondary_energy_carrier"])
        saf_flag = 1.0
        if secondary_energy_carrier not in {"", "none"}:
            saf_flag = agent.scenario_value(
                "saf_availability",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_energy_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
        return bool(technology_flag) and bool(infrastructure_flag) and bool(saf_flag)

    # --- NATMDecisionScorer hooks -------------------------------------------------

    def _compute_revenue(
        self,
        agent: AviationPassengerAirlineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return self.annual_revenue(agent, asset, technology_row, year)

    def _additional_operating_costs(self, revenue: float, technology_row: pd.Series, asset=None) -> float:
        maintenance_cost = revenue * float(technology_row["maintenance_cost_share"])
        wages = revenue * 0.24
        landing_fees = revenue * 0.10
        return maintenance_cost + wages + landing_fees

    def _asset_capacity(
        self,
        agent: AviationPassengerAirlineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return agent.aircraft_passenger_km_capacity(asset, technology_row, year)

    def _segment_capacity(
        self,
        agent: AviationPassengerAirlineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.segment_passenger_km_capacity(segment, year)

    def _allocated_demand(
        self,
        agent: AviationPassengerAirlineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.allocated_passenger_km(segment, year)

    def _apply_technology(
        self,
        agent: AviationPassengerAirlineAgent,
        row_index: int,
        technology_row: pd.Series,
        evaluation: CandidateEvaluation,
        year: int,
        *,
        action: str = "invest",
    ) -> None:
        agent.apply_technology_to_aircraft(
            row_index,
            technology_row,
            evaluation,
            year,
            action=action,
        )

    def _continue_operation(
        self,
        agent: AviationPassengerAirlineAgent,
        row_index: int,
        evaluation: CandidateEvaluation,
        year: int,
    ) -> None:
        agent.continue_aircraft_operation(row_index, evaluation, year)

    # --- Public per-sector aliases (external API preserved exactly) --------------

    def select_technology_for_aircraft(
        self,
        agent: AviationPassengerAirlineAgent,
        aircraft: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
        *,
        row_index: int | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation, str]:
        return self._select_technology_for_asset(
            agent,
            aircraft,
            year,
            initial_ets_balance,
            row_index=row_index,
        )

    def replace_due_aircraft(
        self,
        agent: AviationPassengerAirlineAgent,
        year: int,
        *,
        replacement_rows: list[int] | None = None,
    ) -> None:
        self._replace_due_assets(agent, year, replacement_rows=replacement_rows)

    def add_growth_aircraft(self, agent: AviationPassengerAirlineAgent, year: int) -> None:
        self._add_growth_assets(agent, year)


class LegacyWeightedUtilityCargoLogic(NATMDecisionScorer, AviationCargoDecisionLogic):
    name = LegacyWeightedUtilityLogic.name

    def current_carbon_price(self, agent: AviationCargoAirlineAgent, year: int) -> float:
        scenario_price = agent.scenario_value("carbon_price", year)
        if scenario_price is None:
            return float(agent.model.current_policy_signal.carbon_price)
        # Per-pathway carbon: the active decision scenario's price is authoritative
        # (model-level carbon is the realized-world value, used only as the None fallback above).
        return float(scenario_price)

    def current_mandate_share(
        self,
        agent: AviationCargoAirlineAgent,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        scenario_value = agent.scenario_value(
            "saf_mandate",
            year,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        policy_mandate = float(agent.model.current_policy_signal.aviation.adoption_mandate)
        if scenario_value is None:
            return policy_mandate
        return clamp(max(float(scenario_value), policy_mandate))

    def current_clean_fuel_subsidy(self, agent: AviationCargoAirlineAgent) -> float:
        return float(agent.model.current_policy_signal.aviation.clean_fuel_subsidy)

    def effective_secondary_share(
        self,
        agent: AviationCargoAirlineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        technology_name = clean_scope_value(technology_row["technology_name"])
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        max_share = float(technology_row["maximum_secondary_energy_share"])
        scenario_cap = agent.scenario_value(
            "maximum_secondary_energy_share",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_cap is not None:
            max_share = clamp(float(scenario_cap))
        cap_active = agent.scenario_value(
            "secondary_energy_cap_active",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
            default=1.0 if max_share > 0.0 else 0.0,
        )
        if not bool(cap_active):
            return 0.0
        if max_share <= 0:
            return 0.0
        if int(technology_row["drop_in_fuel"]) == 1:
            mandate_active = agent.scenario_value(
                "drop_in_mandate_active",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
            if not bool(mandate_active):
                return 0.0
            return min(max_share, self.current_mandate_share(agent, technology_row, year))
        return max_share

    def annual_operation_metrics(
        self,
        agent: AviationCargoAirlineAgent,
        aircraft: pd.Series,
        technology_row: pd.Series,
        year: int,
        free_ets_balance: float | None = None,
    ) -> OperationMetrics:
        kilometer_per_kwh = max(float(technology_row["kilometer_per_kwh"]), 1e-6)
        operation_segment = clean_scope_value(aircraft["segment"])
        utilization_factor = agent.segment_utilization_factor(operation_segment, year)
        total_distance = (
            agent.fleet.annual_distance_km_for(aircraft, technology_row) * utilization_factor
        )
        total_energy = total_distance / kilometer_per_kwh

        secondary_share = self.effective_secondary_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )
        primary_energy_quantity = total_energy * (1.0 - secondary_share)
        secondary_energy_quantity = total_energy * secondary_share

        primary_price = agent.scenario_value(
            "primary_energy_price",
            year,
            country=agent.operator_country,
            primary_energy_carrier=clean_scope_value(technology_row["primary_energy_carrier"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=0.0,
        )
        secondary_price = agent.scenario_value(
            "secondary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=0.0,
        )
        carbon_price = self.current_carbon_price(agent, year)
        clean_fuel_subsidy = self.current_clean_fuel_subsidy(agent)
        is_alternative = not agent.technology_catalog.is_conventional_row(technology_row)
        if is_alternative and secondary_energy_quantity > 0.0:
            secondary_price = float(secondary_price) * (1.0 - clean_fuel_subsidy)
        elif is_alternative and is_clean_primary_fuel(technology_row):
            primary_price = float(primary_price) * (1.0 - clean_fuel_subsidy)

        esaf_energy_quantity, esaf_energy_cost, esaf_emission = _esaf_blend(
            agent, year, technology_row, total_energy, secondary_share, clean_fuel_subsidy
        )
        refueleu_saf, refueleu_saf_cost, refueleu_saf_emission = _refueleu_saf_topup(
            agent,
            year,
            technology_row,
            total_energy,
            secondary_share,
            esaf_energy_quantity,
            clean_fuel_subsidy,
        )
        primary_energy_quantity = max(
            primary_energy_quantity - esaf_energy_quantity - refueleu_saf, 0.0
        )
        primary_emission = primary_energy_quantity * float(
            technology_row["primary_energy_emission_factor"],
        )
        secondary_emission = secondary_energy_quantity * float(
            technology_row["secondary_energy_emission_factor"]
        )
        total_emission = (
            primary_emission + secondary_emission + esaf_emission + refueleu_saf_emission
        )
        # EU ETS zero-rates a compliant fuel's biomass/RFNBO share (SAF,
        # e-kerosene, renewable hydrogen) for allowance-surrender purposes,
        # even though its true lifecycle emissions are nonzero. total_emission
        # (used for reporting) stays the real figure; only the ETS-chargeable
        # base excludes whichever carrier(s) -- primary and/or secondary --
        # are zero-rated. The e-SAF blend (e-kerosene) is ETS zero-rated, so it
        # adds to total_emission but never to ets_relevant_emission.
        ets_relevant_emission = 0.0
        if not is_ets_zero_rated_primary(technology_row):
            ets_relevant_emission += primary_emission
        if not is_ets_zero_rated_secondary(technology_row):
            ets_relevant_emission += secondary_emission

        if free_ets_balance is None:
            remaining_ets_allowance = self.yearly_ets_allowance(agent, year)
        else:
            remaining_ets_allowance = max(float(free_ets_balance), 0.0)
        covered_emission = min(remaining_ets_allowance, ets_relevant_emission)
        chargeable_emission = max(ets_relevant_emission - covered_emission, 0.0)
        remaining_ets_allowance = max(remaining_ets_allowance - ets_relevant_emission, 0.0)
        energy_cost = primary_energy_quantity * float(
            primary_price
        ) + secondary_energy_quantity * float(secondary_price) + esaf_energy_cost + refueleu_saf_cost
        # carbon_price is EUR/tonne CO2 (scenario unit: eur_per_tco2), but
        # chargeable_emission is kg CO2 (emission factors are kg CO2/kWh --
        # e.g. kerosene's 0.2636 matches the real ~3.15 kgCO2/kg fuel figure
        # at ~12 kWh/kg). Convert kg -> tonnes before pricing; multiplying
        # kg directly by a EUR/tonne price overstated emission cost 1000x.
        emission_cost = (chargeable_emission / 1000.0) * carbon_price
        return OperationMetrics(
            total_cost=energy_cost + emission_cost,
            total_emission=total_emission,
            primary_energy_quantity=primary_energy_quantity,
            secondary_energy_quantity=secondary_energy_quantity,
            chargeable_emission=chargeable_emission,
            remaining_ets_allowance=remaining_ets_allowance,
            esaf_energy_quantity=esaf_energy_quantity,
            refueleu_saf_quantity=refueleu_saf,
        )

    def yearly_ets_allowance(self, agent: AviationCargoAirlineAgent, year: int) -> float:
        allocation_factor = agent.scenario_value(
            "ets_allocation_factor",
            year,
            operator_name=agent.operator_name,
            default=1.0,
        )
        return agent.free_ets_allocation * max(1.0 - float(allocation_factor), 0.0)

    def annual_revenue(
        self,
        agent: AviationCargoAirlineAgent,
        aircraft: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        operation_segment = clean_scope_value(aircraft["segment"])
        utilization_factor = agent.segment_utilization_factor(operation_segment, year)
        annual_distance = (
            agent.fleet.annual_distance_km_for(aircraft, technology_row) * utilization_factor
        )
        load_factor = agent.scenario_value(
            "load_factor",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        freight_rate = agent.scenario_value(
            "freight_rate",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        payload_capacity_tonnes = (
            float(technology_row.get("payload_capacity_kg", 0.0) or 0.0) / 1000.0
        )
        return (
            payload_capacity_tonnes
            * float(load_factor or 0.0)
            * annual_distance
            * float(freight_rate or 0.0)
        )

    def partial_environmental_utility(self, value: float, thresholds: tuple[float, ...]) -> float:
        if value <= 0.0:
            return 1.0
        if value <= thresholds[0]:
            return 0.9
        if value <= thresholds[1]:
            return 0.6
        if value <= thresholds[2]:
            return 0.4
        if value <= thresholds[3]:
            return 0.2
        return 0.0

    def environmental_utility(self, technology_row: pd.Series) -> float:
        # Thresholds are real-EDB-calibrated: base = max(real conventional
        # aircraft's ICAO/EASA-certified value across the installed fleet) / 4,
        # same linear-quartile structure as the original (arbitrary) constants
        # they replace. See data/archive/registration_matching/
        # fix_aviation_emission_factors.py for the derivation.
        hc = self.partial_environmental_utility(
            float(technology_row["hydrocarbon_factor"]),
            (1.45, 2.89, 4.33, 5.78),
        )
        co = self.partial_environmental_utility(
            float(technology_row["carbon_monoxide_factor"]),
            (11.72, 23.44, 35.16, 46.88),
        )
        nox = self.partial_environmental_utility(
            float(technology_row["nitrogen_oxide_factor"]),
            (17.33, 34.66, 51.98, 69.31),
        )
        smoke = self.partial_environmental_utility(
            float(technology_row["smoke_number_factor"]),
            (2.51, 5.01, 7.52, 10.03),
        )
        co2_primary = 1.0 if float(technology_row["primary_energy_emission_factor"]) == 0.0 else 0.0
        co2_secondary = (
            1.0 if float(technology_row["secondary_energy_emission_factor"]) == 0.0 else 0.0
        )
        return (
            0.10 * hc + 0.10 * co + 0.10 * nox + 0.10 * smoke + 0.30 * (co2_primary + co2_secondary)
        )

    def is_candidate_available(
        self,
        agent: AviationCargoAirlineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> bool:
        technology_name = clean_scope_value(technology_row["technology_name"])
        segment = clean_scope_value(operation_segment)
        service_entry_year = technology_row.get("service_entry_year")
        if pd.notna(service_entry_year) and str(service_entry_year).strip() != "":
            if year < int(float(service_entry_year)):
                return False
        technology_flag = agent.scenario_value(
            "technology_availability",
            year,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        infrastructure_flag = agent.scenario_value(
            "infrastructure_availability",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        saf_pathway = clean_scope_value(technology_row["saf_pathway"])
        secondary_energy_carrier = clean_scope_value(technology_row["secondary_energy_carrier"])
        saf_flag = 1.0
        if secondary_energy_carrier not in {"", "none"}:
            saf_flag = agent.scenario_value(
                "saf_availability",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_energy_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
        return bool(technology_flag) and bool(infrastructure_flag) and bool(saf_flag)

    # --- NATMDecisionScorer hooks -------------------------------------------------

    def _compute_revenue(
        self,
        agent: AviationCargoAirlineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return self.annual_revenue(agent, asset, technology_row, year)

    def _additional_operating_costs(self, revenue: float, technology_row: pd.Series, asset=None) -> float:
        maintenance_cost = revenue * float(technology_row["maintenance_cost_share"])
        wages = revenue * 0.24
        landing_fees = revenue * 0.10
        return maintenance_cost + wages + landing_fees

    def _asset_capacity(
        self,
        agent: AviationCargoAirlineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return agent.aircraft_freight_tonne_km_capacity(asset, technology_row, year)

    def _segment_capacity(self, agent: AviationCargoAirlineAgent, segment: str, year: int) -> float:
        return agent.segment_freight_tonne_km_capacity(segment, year)

    def _allocated_demand(self, agent: AviationCargoAirlineAgent, segment: str, year: int) -> float:
        return agent.allocated_freight_tonne_km(segment, year)

    def _apply_technology(
        self,
        agent: AviationCargoAirlineAgent,
        row_index: int,
        technology_row: pd.Series,
        evaluation: CandidateEvaluation,
        year: int,
        *,
        action: str = "invest",
    ) -> None:
        agent.apply_technology_to_aircraft(
            row_index,
            technology_row,
            evaluation,
            year,
            action=action,
        )

    def _continue_operation(
        self,
        agent: AviationCargoAirlineAgent,
        row_index: int,
        evaluation: CandidateEvaluation,
        year: int,
    ) -> None:
        agent.continue_aircraft_operation(row_index, evaluation, year)

    # --- Public per-sector aliases (external API preserved exactly) --------------

    def select_technology_for_aircraft(
        self,
        agent: AviationCargoAirlineAgent,
        aircraft: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
        *,
        row_index: int | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation, str]:
        return self._select_technology_for_asset(
            agent,
            aircraft,
            year,
            initial_ets_balance,
            row_index=row_index,
        )

    def replace_due_aircraft(
        self,
        agent: AviationCargoAirlineAgent,
        year: int,
        *,
        replacement_rows: list[int] | None = None,
    ) -> None:
        self._replace_due_assets(agent, year, replacement_rows=replacement_rows)

    def add_growth_aircraft(self, agent: AviationCargoAirlineAgent, year: int) -> None:
        self._add_growth_assets(agent, year)


class LegacyWeightedUtilityMaritimeCargoLogic(NATMDecisionScorer, MaritimeCargoDecisionLogic):
    name = LegacyWeightedUtilityLogic.name

    def current_carbon_price(self, agent: MaritimeCargoShiplineAgent, year: int) -> float:
        scenario_price = agent.scenario_value("carbon_tax", year)
        if scenario_price is None:
            scenario_price = agent.scenario_value("carbon_price", year)
        if scenario_price is None:
            return float(agent.model.current_policy_signal.carbon_price)
        # Per-pathway carbon: the active decision scenario's price is authoritative
        # (model-level carbon is the realized-world value, used only as the None fallback above).
        return float(scenario_price)

    def current_biofuel_mandate(
        self,
        agent: MaritimeCargoShiplineAgent,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        scenario_value = agent.scenario_value(
            "biofuel_mandate",
            year,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_value is None:
            scenario_value = agent.scenario_value(
                "adoption_mandate",
                year,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
            )
        policy_mandate = float(agent.model.current_policy_signal.maritime.adoption_mandate)
        if scenario_value is None:
            return policy_mandate
        return clamp(max(float(scenario_value), policy_mandate))

    def current_reported_emission_share(
        self,
        agent: MaritimeCargoShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        scenario_value = agent.scenario_value(
            "reported_emission",
            year,
            country=agent.operator_country,
            operator_name=agent.operator_name,
            segment=clean_scope_value(operation_segment),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=None,
        )
        if scenario_value is None:
            scenario_value = technology_row.get("reported_emission_factor", 1.0)
        return max(float(scenario_value or 0.0), 0.0)

    def current_clean_fuel_subsidy(self, agent: MaritimeCargoShiplineAgent) -> float:
        return float(agent.model.current_policy_signal.maritime.clean_fuel_subsidy)

    def effective_secondary_share(
        self,
        agent: MaritimeCargoShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        technology_name = clean_scope_value(technology_row["technology_name"])
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        max_share = float(technology_row["maximum_secondary_energy_share"])
        scenario_cap = agent.scenario_value(
            "maximum_secondary_energy_share",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_cap is not None:
            max_share = clamp(float(scenario_cap))
        elif (
            legacy_cap := agent.scenario_value(
                "maximum_secondary_energy",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=None,
            )
        ) is not None:
            max_share = clamp(float(legacy_cap))
        cap_active = agent.scenario_value(
            "secondary_energy_cap_active",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
            default=1.0 if max_share > 0.0 else 0.0,
        )
        if cap_active is None:
            cap_active = agent.scenario_value(
                "maximum_cap_secondary_energy",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0 if max_share > 0.0 else 0.0,
            )
        if not bool(cap_active) or max_share <= 0.0:
            return 0.0
        if int(technology_row["drop_in_fuel"]) == 1:
            mandate_active = agent.scenario_value(
                "drop_in_mandate_active",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
            if mandate_active is None:
                mandate_active = agent.scenario_value(
                    "drop_in_fuel_mandate",
                    year,
                    country=agent.operator_country,
                    segment=segment,
                    technology_name=technology_name,
                    secondary_energy_carrier=secondary_carrier,
                    saf_pathway=saf_pathway,
                    default=1.0,
                )
            if not bool(mandate_active):
                return 0.0
            # Voluntary blend: the FuelEU obligation applies to every ship, so a
            # biofuel ship is one that burns the maximum blend by choice.
            return max_share
        return max_share

    def annual_operation_metrics(
        self,
        agent: MaritimeCargoShiplineAgent,
        vessel: pd.Series,
        technology_row: pd.Series,
        year: int,
        free_ets_balance: float | None = None,
    ) -> OperationMetrics:
        operation_segment = clean_scope_value(vessel["segment"])
        utilization_factor = agent.segment_utilization_factor(operation_segment, year)
        # Real per-vessel annual distance when available (see
        # vessel_freight_tonne_km_capacity for why trip_length_km *
        # trip_days_per_year alone is wrong -- confirmed up to ~36x too high
        # against a real vessel's actual MRV-reported distance).
        total_distance = agent.fleet.annual_distance_km_for(vessel, technology_row) * utilization_factor
        # Real per-vessel EU MRV-reported annual energy/CO2 (for this exact
        # technology, i.e. the vessel hasn't since switched away from it) --
        # used directly instead of kilometer_per_kwh/carbondioxide_factor,
        # which were checked against this same real data and found
        # independently miscalibrated by 6-170x (kilometer_per_kwh too
        # optimistic) and ~10x (carbondioxide_factor too low), in opposite
        # directions, so patching only the distance formula above actually
        # made reported emissions worse, not better, for these vessels.
        # Both real_energy and real_emission are this vessel's REAL,
        # observed-at-full-utilization annual totals, so they are scaled by
        # the same utilization_factor as the catalog-formula branch below --
        # otherwise the ~95% of this fleet using real per-vessel MRV data
        # would stay completely unresponsive to declining/rising scenario
        # demand while only the small catalog-fallback minority responded.
        real_energy = agent.fleet.real_annual_energy_kwh_for(vessel, technology_row)
        real_emission = agent.fleet.real_annual_emission_kg_for(vessel, technology_row)
        if real_energy is None or real_emission is None:
            real_energy, real_emission = self._switched_real_energy(agent, vessel, technology_row)
        uses_real_data = real_energy is not None and real_emission is not None
        if uses_real_data:
            total_energy = real_energy * utilization_factor
        else:
            kilometer_per_kwh = max(float(technology_row["kilometer_per_kwh"]), 1e-6)
            total_energy = total_distance / kilometer_per_kwh
        secondary_share = self.effective_secondary_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )
        primary_energy_quantity = total_energy * (1.0 - secondary_share)
        secondary_energy_quantity = total_energy * secondary_share

        primary_price = agent.scenario_value(
            "primary_energy_price",
            year,
            country=agent.operator_country,
            primary_energy_carrier=clean_scope_value(technology_row["primary_energy_carrier"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=0.0,
        )
        secondary_price = agent.scenario_value(
            "secondary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=0.0,
        )
        tertiary_price = agent.scenario_value(
            "tertiary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=None,
        )
        carbon_price = self.current_carbon_price(agent, year)
        clean_fuel_subsidy = self.current_clean_fuel_subsidy(agent)
        is_alternative = not agent.technology_catalog.is_conventional_row(technology_row)
        if int(technology_row["drop_in_fuel"]) == 1 and tertiary_price is not None:
            secondary_price = tertiary_price
        if is_alternative and secondary_energy_quantity > 0.0:
            secondary_price = float(secondary_price) * (1.0 - clean_fuel_subsidy)
        elif is_alternative and is_clean_primary_fuel(technology_row):
            primary_price = float(primary_price) * (1.0 - clean_fuel_subsidy)

        carbondioxide_factor = float(technology_row.get("carbondioxide_factor", 0.0) or 0.0)
        zero_rated = is_ets_zero_rated_secondary(technology_row)
        zero_rated_primary = is_ets_zero_rated_primary(technology_row)
        if uses_real_data:
            total_emission = real_emission * utilization_factor
            # No real fuel-mix breakdown to split zero-rated share from;
            # approximate it the same way the carbondioxide_factor branch
            # below does, by the modeled secondary carrier's share of energy.
            if zero_rated and total_energy > 0.0:
                ets_relevant_emission = total_emission * (primary_energy_quantity / total_energy)
            else:
                ets_relevant_emission = total_emission
        elif carbondioxide_factor > 0.0:
            total_emission = carbondioxide_factor * total_energy
            # carbondioxide_factor blends primary+secondary into one factor,
            # so there is no direct primary/secondary emission split to
            # exclude from. Approximate the ETS-zero-rated share by the
            # secondary carrier's share of total energy consumed.
            if zero_rated and total_energy > 0.0:
                ets_relevant_emission = total_emission * (primary_energy_quantity / total_energy)
            else:
                ets_relevant_emission = total_emission
        else:
            primary_emission = primary_energy_quantity * float(
                technology_row["primary_energy_emission_factor"],
            )
            secondary_emission = secondary_energy_quantity * float(
                technology_row["secondary_energy_emission_factor"],
            )
            total_emission = primary_emission + secondary_emission
            # EU ETS zero-rates a compliant fuel's biomass/RFNBO share (e.g.
            # maritime biofuel, or renewable hydrogen used directly as the
            # primary fuel) for allowance-surrender purposes, even though its
            # true lifecycle emissions are nonzero. total_emission (used for
            # reporting) stays the real figure; only the ETS-chargeable base
            # excludes whichever carrier(s) are zero-rated.
            ets_relevant_emission = 0.0
            if not zero_rated_primary:
                ets_relevant_emission += primary_emission
            if not zero_rated:
                ets_relevant_emission += secondary_emission

        if zero_rated and str(technology_row["secondary_energy_carrier"]) == "biofuel":
            # carbondioxide_factor is the fossil part; biofuel counts with its
            # lifecycle factor in reported CO2 and is zero-rated under the ETS.
            total_emission = ets_relevant_emission + secondary_energy_quantity * 0.0536
        fueleu_share = self.fueleu_biofuel_share(
            agent, vessel, technology_row, year, secondary_share,
        )
        fueleu_biofuel = total_energy * fueleu_share
        fueleu_biofuel_price = agent.scenario_value(
            "secondary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier="biofuel",
            saf_pathway="fame",
            default=0.0,
        )
        primary_energy_quantity *= 1.0 - fueleu_share
        secondary_energy_quantity *= 1.0 - fueleu_share
        ets_relevant_emission *= 1.0 - fueleu_share
        total_emission = total_emission * (1.0 - fueleu_share) + (
            fueleu_biofuel * BIOFUEL_LIFECYCLE_KG_PER_KWH
        )
        reported_emission = ets_relevant_emission * self.current_reported_emission_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )
        if str(vessel.get("ets_covered", 1)) in {"0", "0.0"}:
            reported_emission = 0.0

        if free_ets_balance is None:
            remaining_ets_allowance = self.yearly_ets_allowance(agent, year)
        else:
            remaining_ets_allowance = max(float(free_ets_balance), 0.0)
        covered_emission = min(remaining_ets_allowance, reported_emission)
        chargeable_emission = max(reported_emission - covered_emission, 0.0)
        remaining_ets_allowance = max(remaining_ets_allowance - reported_emission, 0.0)

        energy_cost = primary_energy_quantity * float(
            primary_price
        ) + secondary_energy_quantity * float(secondary_price) + (
            fueleu_biofuel * float(fueleu_biofuel_price)
        )
        # carbon_price is EUR/tonne CO2 (scenario unit: eur_per_tco2), but
        # chargeable_emission is kg CO2 (emission factors are kg CO2/kWh --
        # e.g. kerosene's 0.2636 matches the real ~3.15 kgCO2/kg fuel figure
        # at ~12 kWh/kg). Convert kg -> tonnes before pricing; multiplying
        # kg directly by a EUR/tonne price overstated emission cost 1000x.
        emission_cost = (chargeable_emission / 1000.0) * carbon_price
        return OperationMetrics(
            total_cost=energy_cost + emission_cost,
            total_emission=total_emission,
            primary_energy_quantity=primary_energy_quantity,
            secondary_energy_quantity=secondary_energy_quantity,
            fueleu_biofuel_quantity=fueleu_biofuel,
            chargeable_emission=chargeable_emission,
            remaining_ets_allowance=remaining_ets_allowance,
        )

    def fueleu_biofuel_share(self, agent, vessel, technology_row, year, secondary_share):
        """Biofuel share of energy needed to meet Regulation (EU) 2023/1805, Art. 4.

        Covers ships of 5,000 GT and above; only the energy in scope (all of
        intra-EU voyages and berth, half of extra-EU voyages) must comply.
        """
        limit = agent.scenario_value("fueleu_ghg_intensity_limit", year, default=None)
        if limit is None or str(vessel.get("ets_covered", 1)) in {"0", "0.0"}:
            return 0.0
        covered = float(technology_row.get("reported_emission_factor", 1.0))
        covered = float(technology_row["fueleu_covered_share"]) if (
            "fueleu_covered_share" in technology_row.index
        ) else covered
        first = FUELEU_WTW[str(technology_row["primary_energy_carrier"])]
        second = FUELEU_WTW.get(str(technology_row["secondary_energy_carrier"]), first)
        bio = FUELEU_WTW["biofuel"]

        def needed(intensity):
            if intensity <= float(limit):
                return 0.0
            return min((intensity - float(limit)) / (intensity - bio), 1.0) * covered

        if str(technology_row["secondary_energy_carrier"]) == "biofuel":
            return max(needed(first) - secondary_share, 0.0) / (1.0 - secondary_share)
        return needed((1.0 - secondary_share) * first + secondary_share * second)

    def _switched_real_energy(self, agent, vessel, technology_row):
        recorded = vessel.get("real_data_technology_base", pd.NA)
        if pd.isna(recorded) or not str(recorded).strip():
            return None, None
        old = agent.technology_row(str(recorded))
        energy = agent.fleet.real_annual_energy_kwh_for(vessel, old)
        emission = agent.fleet.real_annual_emission_kg_for(vessel, old)
        old_factor = float(old.get("carbondioxide_factor", 0.0) or 0.0)
        new_factor = float(technology_row.get("carbondioxide_factor", 0.0) or 0.0)
        if energy is None or emission is None or old_factor <= 0.0 or new_factor <= 0.0:
            return None, None
        ratio = float(old["kilometer_per_kwh"]) / float(technology_row["kilometer_per_kwh"])
        if str(recorded).startswith("lng_"):
            # Measured LNG ships burn a ship-specific LNG/oil mix, so their CO2 is
            # rebuilt from the measured energy, not scaled from the measured CO2.
            return energy * ratio, energy * ratio * new_factor
        return energy * ratio, emission * ratio * new_factor / old_factor

    def yearly_ets_allowance(self, agent: MaritimeCargoShiplineAgent, year: int) -> float:
        allocation_factor = agent.scenario_value(
            "ets_allocation_factor",
            year,
            operator_name=agent.operator_name,
            default=1.0,
        )
        return agent.free_ets_allocation * max(1.0 - float(allocation_factor), 0.0)

    def annual_revenue(
        self,
        agent: MaritimeCargoShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
        vessel: pd.Series,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        utilization_factor = agent.segment_utilization_factor(segment, year)
        annual_distance = agent.fleet.annual_distance_km_for(vessel, technology_row)
        load_factor = agent.scenario_value(
            "load_factor",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        freight_rate = agent.scenario_value(
            "freight_rate",
            year,
            operator_name=agent.operator_name,
            default=0.0,
        )
        cargo_capacity_tonnes = agent.cargo_capacity_tonnes(technology_row, vessel)
        return (
            cargo_capacity_tonnes
            * float(load_factor or 0.0)
            * annual_distance
            * utilization_factor
            * float(freight_rate or 0.0)
        )

    def partial_environmental_utility(self, value: float, thresholds: tuple[float, ...]) -> float:
        if value <= 0.0:
            return 1.0
        if value <= thresholds[0]:
            return 0.9
        if value <= thresholds[1]:
            return 0.6
        if value <= thresholds[2]:
            return 0.4
        if value <= thresholds[3]:
            return 0.2
        return 0.0

    def environmental_utility(self, technology_row: pd.Series) -> float:
        sox = self._partial_utility_sox(
            float(technology_row.get("sulphur_factor", 0.0) or 0.0),
        )
        co2 = self._partial_utility_co2(
            float(technology_row.get("carbondioxide_factor", 0.0) or 0.0),
        )
        nox = self._partial_utility_nox(float(technology_row["nitrogen_oxide_factor"]))
        smoke = self._partial_utility_smoke(float(technology_row["smoke_number_factor"]))
        return 0.30 * sox + 0.30 * co2 + 0.20 * nox + 0.20 * smoke

    def _partial_utility_sox(self, value: float) -> float:
        thresholds = (
            0.000878,
            0.00215,
            0.009563,
            0.01911,
            0.0200565,
            0.0238625,
            0.02865,
            0.04773,
        )
        scores = (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2)
        if value <= 0.0:
            return 1.0
        for threshold, score in zip(thresholds, scores, strict=True):
            if value <= threshold:
                return score
        return 0.1

    def _partial_utility_co2(self, value: float) -> float:
        thresholds = (
            0.000135625,
            0.003612,
            0.0078484,
            0.01014839,
            0.018501,
            0.019621,
            0.026899792,
        )
        scores = (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3)
        if value <= 0.0:
            return 1.0
        for threshold, score in zip(thresholds, scores, strict=True):
            if value <= threshold:
                return score
        return 0.2

    def _partial_utility_nox(self, value: float) -> float:
        thresholds = (
            0.0020308,
            0.010154,
            0.0386275,
            0.048391,
            0.05077,
            0.0549,
            0.06386,
            0.06834,
            0.0773,
        )
        scores = (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1)
        if value <= 0.0:
            return 1.0
        for threshold, score in zip(thresholds, scores, strict=True):
            if value <= threshold:
                return score
        return 0.05

    def _partial_utility_smoke(self, value: float) -> float:
        thresholds = (
            0.000022,
            0.00036,
            0.0009,
            0.00294,
            0.0030829,
            0.0043288,
            0.00436,
            0.0072,
        )
        scores = (0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2)
        if value <= 0.0:
            return 1.0
        for threshold, score in zip(thresholds, scores, strict=True):
            if value <= threshold:
                return score
        return 0.1

    def is_candidate_available(
        self,
        agent: MaritimeCargoShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> bool:
        technology_name = clean_scope_value(technology_row["technology_name"])
        segment = clean_scope_value(operation_segment)
        service_entry_year = technology_row.get("service_entry_year")
        if pd.notna(service_entry_year) and str(service_entry_year).strip() != "":
            if year < int(float(service_entry_year)):
                return False
        technology_flag = agent.scenario_value(
            "technology_availability",
            year,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        infrastructure_flag = agent.scenario_value(
            "infrastructure_availability",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        saf_pathway = clean_scope_value(technology_row["saf_pathway"])
        secondary_energy_carrier = clean_scope_value(technology_row["secondary_energy_carrier"])
        biofuel_flag = 1.0
        if secondary_energy_carrier not in {"", "none"}:
            biofuel_flag = agent.scenario_value(
                "biofuel_availability",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_energy_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
        return bool(technology_flag) and bool(infrastructure_flag) and bool(biofuel_flag)

    # --- NATMDecisionScorer hooks -------------------------------------------------

    def _compute_revenue(
        self,
        agent: MaritimeCargoShiplineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return self.annual_revenue(agent, technology_row, year, str(asset["segment"]), asset)

    def _additional_operating_costs(self, revenue: float, technology_row: pd.Series, asset=None) -> float:
        maintenance_cost = (
            ship_capex(technology_row, asset)
            * float(technology_row["maintenance_cost_share"])
        )
        crew_cost = revenue * 0.18
        port_fees = revenue * 0.08
        cargo_handling = revenue * 0.06
        return maintenance_cost + crew_cost + port_fees + cargo_handling

    def _asset_capacity(
        self,
        agent: MaritimeCargoShiplineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return agent.vessel_freight_tonne_km_capacity(asset, technology_row, year)

    def _segment_capacity(
        self,
        agent: MaritimeCargoShiplineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.segment_freight_tonne_km_capacity(segment, year)

    def _allocated_demand(
        self,
        agent: MaritimeCargoShiplineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.allocated_freight_tonne_km(segment, year)

    def _apply_technology(
        self,
        agent: MaritimeCargoShiplineAgent,
        row_index: int,
        technology_row: pd.Series,
        evaluation: CandidateEvaluation,
        year: int,
        *,
        action: str = "invest",
    ) -> None:
        agent.apply_technology_to_vessel(row_index, technology_row, evaluation, year, action=action)

    def _continue_operation(
        self,
        agent: MaritimeCargoShiplineAgent,
        row_index: int,
        evaluation: CandidateEvaluation,
        year: int,
    ) -> None:
        agent.continue_vessel_operation(row_index, evaluation, year)

    # --- Public per-sector aliases (external API preserved exactly) --------------

    def select_technology_for_vessel(
        self,
        agent: MaritimeCargoShiplineAgent,
        vessel: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
        *,
        row_index: int | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation, str]:
        return self._select_technology_for_asset(
            agent,
            vessel,
            year,
            initial_ets_balance,
            row_index=row_index,
        )

    def replace_due_vessels(
        self,
        agent: MaritimeCargoShiplineAgent,
        year: int,
        *,
        replacement_rows: list[int] | None = None,
    ) -> None:
        self._replace_due_assets(agent, year, replacement_rows=replacement_rows)

    def add_growth_vessels(self, agent: MaritimeCargoShiplineAgent, year: int) -> None:
        self._add_growth_assets(agent, year)


class LegacyWeightedUtilityMaritimePassengerLogic(
    NATMDecisionScorer,
    MaritimePassengerDecisionLogic,
):
    name = LegacyWeightedUtilityLogic.name

    cabin_names = (
        "passenger_economy_class",
        "passenger_premium_class",
        "passenger_overnight_cabin",
        "passenger_business_class",
        "passenger_family_cabin",
    )

    def current_carbon_price(self, agent: MaritimePassengerShiplineAgent, year: int) -> float:
        scenario_price = agent.scenario_value("carbon_tax", year)
        if scenario_price is None:
            scenario_price = agent.scenario_value("carbon_price", year)
        if scenario_price is None:
            return float(agent.model.current_policy_signal.carbon_price)
        # Per-pathway carbon: the active decision scenario's price is authoritative
        # (model-level carbon is the realized-world value, used only as the None fallback above).
        return float(scenario_price)

    def current_biofuel_mandate(
        self,
        agent: MaritimePassengerShiplineAgent,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        scenario_value = agent.scenario_value(
            "biofuel_mandate",
            year,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_value is None:
            scenario_value = agent.scenario_value(
                "adoption_mandate",
                year,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
            )
        policy_mandate = float(agent.model.current_policy_signal.maritime.adoption_mandate)
        if scenario_value is None:
            return policy_mandate
        return clamp(max(float(scenario_value), policy_mandate))

    def current_reported_emission_share(
        self,
        agent: MaritimePassengerShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        scenario_value = agent.scenario_value(
            "reported_emission",
            year,
            country=agent.operator_country,
            operator_name=agent.operator_name,
            segment=clean_scope_value(operation_segment),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=None,
        )
        if scenario_value is None:
            scenario_value = technology_row.get("reported_emission_factor", 1.0)
        return max(float(scenario_value or 0.0), 0.0)

    def current_clean_fuel_subsidy(self, agent: MaritimePassengerShiplineAgent) -> float:
        return float(agent.model.current_policy_signal.maritime.clean_fuel_subsidy)

    def effective_secondary_share(
        self,
        agent: MaritimePassengerShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        technology_name = clean_scope_value(technology_row["technology_name"])
        secondary_carrier = clean_scope_value(technology_row.get("secondary_energy_carrier", ""))
        saf_pathway = clean_scope_value(technology_row.get("saf_pathway", ""))
        max_share = float(technology_row["maximum_secondary_energy_share"])
        scenario_cap = agent.scenario_value(
            "maximum_secondary_energy_share",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
        )
        if scenario_cap is not None:
            max_share = clamp(float(scenario_cap))
        elif (
            legacy_cap := agent.scenario_value(
                "maximum_secondary_energy",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=None,
            )
        ) is not None:
            max_share = clamp(float(legacy_cap))

        cap_active = agent.scenario_value(
            "secondary_energy_cap_active",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            secondary_energy_carrier=secondary_carrier,
            saf_pathway=saf_pathway,
            default=1.0 if max_share > 0.0 else 0.0,
        )
        if cap_active is None:
            cap_active = agent.scenario_value(
                "maximum_cap_secondary_energy",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0 if max_share > 0.0 else 0.0,
            )
        if not bool(cap_active) or max_share <= 0.0:
            return 0.0
        if int(technology_row["drop_in_fuel"]) == 1:
            mandate_active = agent.scenario_value(
                "drop_in_mandate_active",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
            if mandate_active is None:
                mandate_active = agent.scenario_value(
                    "drop_in_fuel_mandate",
                    year,
                    country=agent.operator_country,
                    segment=segment,
                    technology_name=technology_name,
                    secondary_energy_carrier=secondary_carrier,
                    saf_pathway=saf_pathway,
                    default=1.0,
                )
            if not bool(mandate_active):
                return 0.0
            return min(max_share, self.current_biofuel_mandate(agent, technology_row, year))
        return max_share

    def annual_operation_metrics(
        self,
        agent: MaritimePassengerShiplineAgent,
        vessel: pd.Series,
        technology_row: pd.Series,
        year: int,
        free_ets_balance: float | None = None,
    ) -> OperationMetrics:
        trip_length = float(technology_row["trip_length_km"])
        trip_days = float(technology_row["trip_days_per_year"])
        kilometer_per_kwh = max(float(technology_row["kilometer_per_kwh"]), 1e-6)
        total_distance = trip_length * trip_days
        total_energy = total_distance / kilometer_per_kwh

        operation_segment = clean_scope_value(vessel["segment"])
        secondary_share = self.effective_secondary_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )
        primary_energy_quantity = total_energy * (1.0 - secondary_share)
        secondary_energy_quantity = total_energy * secondary_share

        primary_price = agent.scenario_value(
            "primary_energy_price",
            year,
            country=agent.operator_country,
            primary_energy_carrier=clean_scope_value(technology_row["primary_energy_carrier"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=0.0,
        )
        secondary_price = agent.scenario_value(
            "secondary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=0.0,
        )
        tertiary_price = agent.scenario_value(
            "tertiary_energy_price",
            year,
            country=agent.operator_country,
            secondary_energy_carrier=clean_scope_value(technology_row["secondary_energy_carrier"]),
            saf_pathway=clean_scope_value(technology_row["saf_pathway"]),
            default=None,
        )
        carbon_price = self.current_carbon_price(agent, year)
        clean_fuel_subsidy = self.current_clean_fuel_subsidy(agent)
        is_alternative = not agent.technology_catalog.is_conventional_row(technology_row)

        if int(technology_row["drop_in_fuel"]) == 1 and tertiary_price is not None:
            secondary_price = tertiary_price
        if is_alternative and secondary_energy_quantity > 0.0:
            secondary_price = float(secondary_price) * (1.0 - clean_fuel_subsidy)
        elif is_alternative and is_clean_primary_fuel(technology_row):
            primary_price = float(primary_price) * (1.0 - clean_fuel_subsidy)

        primary_emission = primary_energy_quantity * float(
            technology_row["primary_energy_emission_factor"],
        )
        secondary_emission = secondary_energy_quantity * float(
            technology_row["secondary_energy_emission_factor"],
        )
        total_emission = primary_emission + secondary_emission
        # EU ETS zero-rates a compliant drop-in fuel's biomass/RFNBO share
        # for allowance-surrender purposes, even though its true lifecycle
        # emissions are nonzero. total_emission (used for reporting) stays
        # the real figure; only the ETS-chargeable base excludes it.
        ets_relevant_emission = (
            primary_emission if is_ets_zero_rated_secondary(technology_row) else total_emission
        )
        reported_emission = ets_relevant_emission * self.current_reported_emission_share(
            agent,
            technology_row,
            year,
            operation_segment,
        )

        if free_ets_balance is None:
            remaining_ets_allowance = self.yearly_ets_allowance(agent, year)
        else:
            remaining_ets_allowance = max(float(free_ets_balance), 0.0)
        covered_emission = min(remaining_ets_allowance, reported_emission)
        chargeable_emission = max(reported_emission - covered_emission, 0.0)
        remaining_ets_allowance = max(remaining_ets_allowance - reported_emission, 0.0)

        energy_cost = primary_energy_quantity * float(
            primary_price
        ) + secondary_energy_quantity * float(secondary_price)
        # carbon_price is EUR/tonne CO2 (scenario unit: eur_per_tco2), but
        # chargeable_emission is kg CO2 (emission factors are kg CO2/kWh --
        # e.g. kerosene's 0.2636 matches the real ~3.15 kgCO2/kg fuel figure
        # at ~12 kWh/kg). Convert kg -> tonnes before pricing; multiplying
        # kg directly by a EUR/tonne price overstated emission cost 1000x.
        emission_cost = (chargeable_emission / 1000.0) * carbon_price
        return OperationMetrics(
            total_cost=energy_cost + emission_cost,
            total_emission=total_emission,
            primary_energy_quantity=primary_energy_quantity,
            secondary_energy_quantity=secondary_energy_quantity,
            chargeable_emission=chargeable_emission,
            remaining_ets_allowance=remaining_ets_allowance,
        )

    def yearly_ets_allowance(self, agent: MaritimePassengerShiplineAgent, year: int) -> float:
        allocation_factor = agent.scenario_value(
            "ets_allocation_factor",
            year,
            operator_name=agent.operator_name,
            default=1.0,
        )
        return agent.free_ets_allocation * max(1.0 - float(allocation_factor), 0.0)

    def annual_revenue(
        self,
        agent: MaritimePassengerShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> float:
        segment = clean_scope_value(operation_segment)
        annual_distance = float(technology_row["trip_length_km"]) * float(
            technology_row["trip_days_per_year"],
        )
        capacity_by_cabin = agent.passenger_capacity_by_cabin(technology_row)
        ticket_revenue = 0.0
        total_occupied_passengers = 0.0

        for cabin_name in self.cabin_names:
            capacity = capacity_by_cabin.get(cabin_name, 0.0)
            if capacity <= 0.0:
                continue
            occupancy = agent.cabin_occupancy(cabin_name, year, segment)
            ticket_rate = agent.cabin_ticket_rate(cabin_name, year, segment)
            occupied_passengers = capacity * occupancy
            total_occupied_passengers += occupied_passengers
            ticket_revenue += occupied_passengers * annual_distance * ticket_rate

        onboard_spending = agent.scenario_value(
            "onboard_spending",
            year,
            operator_name=agent.operator_name,
            segment=segment,
            default=None,
        )
        if onboard_spending is None:
            onboard_spending = agent.scenario_value(
                "onboard_spending",
                year,
                operator_name=agent.operator_name,
                default=0.0,
            )
        onboard_revenue = (
            total_occupied_passengers
            * annual_distance
            * float(
                onboard_spending or 0.0,
            )
        )
        return ticket_revenue + onboard_revenue

    def environmental_utility(self, technology_row: pd.Series) -> float:
        hydrocarbon = self._partial_utility_hydrocarbon(
            float(technology_row["hydrocarbon_factor"]),
        )
        carbon_monoxide = self._partial_utility_carbon_monoxide(
            float(technology_row["carbon_monoxide_factor"]),
        )
        nitrogen_oxide = self._partial_utility_nitrogen_oxide(
            float(technology_row["nitrogen_oxide_factor"]),
        )
        smoke_number = self._partial_utility_smoke_number(
            float(technology_row["smoke_number_factor"]),
        )
        co2_primary = self._partial_utility_co2_primary(
            float(technology_row["primary_energy_emission_factor"]),
        )
        co2_secondary = self._partial_utility_co2_secondary(
            float(technology_row["secondary_energy_emission_factor"]),
        )
        return (
            0.2 * hydrocarbon
            + 0.2 * carbon_monoxide
            + 0.2 * nitrogen_oxide
            + 0.2 * smoke_number
            + 0.1 * (co2_primary + co2_secondary)
        )

    def _partial_utility_hydrocarbon(self, value: float) -> float:
        if value <= 0.0:
            return 1.0
        if value <= 148.0:
            return 0.9
        if value <= 296.0:
            return 0.6
        if value <= 444.0:
            return 0.4
        if value <= 592.0:
            return 0.2
        return 0.0

    def _partial_utility_carbon_monoxide(self, value: float) -> float:
        if value <= 0.0:
            return 1.0
        if value <= 131.8:
            return 0.9
        if value <= 263.6:
            return 0.6
        if value <= 395.4:
            return 0.4
        if value <= 527.2:
            return 0.2
        return 0.0

    def _partial_utility_nitrogen_oxide(self, value: float) -> float:
        if value <= 0.0:
            return 1.0
        if value <= 16.78:
            return 0.9
        if value <= 33.56:
            return 0.6
        if value <= 50.34:
            return 0.4
        if value <= 67.12:
            return 0.2
        return 0.0

    def _partial_utility_smoke_number(self, value: float) -> float:
        if value <= 0.0:
            return 1.0
        if value <= 15.6:
            return 0.9
        if value <= 31.2:
            return 0.6
        if value <= 46.8:
            return 0.4
        if value <= 62.4:
            return 0.2
        return 0.0

    def _partial_utility_co2_primary(self, value: float) -> float:
        return 1.0 if value <= 0.0 else 0.0

    def _partial_utility_co2_secondary(self, value: float) -> float:
        return 1.0 if value <= 0.0 else 0.0

    def is_candidate_available(
        self,
        agent: MaritimePassengerShiplineAgent,
        technology_row: pd.Series,
        year: int,
        operation_segment: str,
    ) -> bool:
        technology_name = clean_scope_value(technology_row["technology_name"])
        segment = clean_scope_value(operation_segment)
        service_entry_year = technology_row.get("service_entry_year")
        if pd.notna(service_entry_year) and str(service_entry_year).strip() != "":
            if year < int(float(service_entry_year)):
                return False
        technology_flag = agent.scenario_value(
            "technology_availability",
            year,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        infrastructure_flag = agent.scenario_value(
            "infrastructure_availability",
            year,
            country=agent.operator_country,
            segment=segment,
            technology_name=technology_name,
            default=1.0,
        )
        saf_pathway = clean_scope_value(technology_row["saf_pathway"])
        secondary_energy_carrier = clean_scope_value(technology_row["secondary_energy_carrier"])
        biofuel_flag = 1.0
        if secondary_energy_carrier not in {"", "none"}:
            biofuel_flag = agent.scenario_value(
                "biofuel_availability",
                year,
                country=agent.operator_country,
                segment=segment,
                technology_name=technology_name,
                secondary_energy_carrier=secondary_energy_carrier,
                saf_pathway=saf_pathway,
                default=1.0,
            )
        return bool(technology_flag) and bool(infrastructure_flag) and bool(biofuel_flag)

    # --- NATMDecisionScorer hooks -------------------------------------------------

    def _compute_revenue(
        self,
        agent: MaritimePassengerShiplineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return self.annual_revenue(agent, technology_row, year, str(asset["segment"]))

    def _additional_operating_costs(self, revenue: float, technology_row: pd.Series, asset=None) -> float:
        uses_drop_in_branch = (
            int(technology_row["drop_in_fuel"]) == 1
            and float(technology_row["maximum_secondary_energy_share"]) > 0.0
        )
        maintenance_cost = revenue * float(technology_row["maintenance_cost_share"])
        crew_cost = revenue * 0.24
        port_fees = revenue * 0.10
        passenger_service_cost = 0.0 if uses_drop_in_branch else revenue * 0.10
        return maintenance_cost + crew_cost + port_fees + passenger_service_cost

    def _asset_capacity(
        self,
        agent: MaritimePassengerShiplineAgent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> float:
        return agent.vessel_passenger_km_capacity(asset, technology_row, year)

    def _segment_capacity(
        self,
        agent: MaritimePassengerShiplineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.segment_passenger_km_capacity(segment, year)

    def _allocated_demand(
        self,
        agent: MaritimePassengerShiplineAgent,
        segment: str,
        year: int,
    ) -> float:
        return agent.allocated_passenger_km(segment, year)

    def _apply_technology(
        self,
        agent: MaritimePassengerShiplineAgent,
        row_index: int,
        technology_row: pd.Series,
        evaluation: CandidateEvaluation,
        year: int,
        *,
        action: str = "invest",
    ) -> None:
        agent.apply_technology_to_vessel(row_index, technology_row, evaluation, year, action=action)

    def _continue_operation(
        self,
        agent: MaritimePassengerShiplineAgent,
        row_index: int,
        evaluation: CandidateEvaluation,
        year: int,
    ) -> None:
        agent.continue_vessel_operation(row_index, evaluation, year)

    def _payback_year_fallback(self, life_time: int, max_npv_year: int) -> int:
        """Maritime passenger uses the best-NPV-so-far year as its fallback,
        instead of the conservative life_time default every other sector uses."""
        del life_time
        return max_npv_year

    # --- Public per-sector aliases (external API preserved exactly) --------------

    def select_technology_for_vessel(
        self,
        agent: MaritimePassengerShiplineAgent,
        vessel: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
        *,
        row_index: int | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation, str]:
        return self._select_technology_for_asset(
            agent,
            vessel,
            year,
            initial_ets_balance,
            row_index=row_index,
        )

    def replace_due_vessels(
        self,
        agent: MaritimePassengerShiplineAgent,
        year: int,
        *,
        replacement_rows: list[int] | None = None,
    ) -> None:
        self._replace_due_assets(agent, year, replacement_rows=replacement_rows)

    def add_growth_vessels(self, agent: MaritimePassengerShiplineAgent, year: int) -> None:
        self._add_growth_assets(agent, year)
