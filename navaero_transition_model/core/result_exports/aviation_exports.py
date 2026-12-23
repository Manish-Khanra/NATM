from __future__ import annotations

from pathlib import Path

import pandas as pd


class AircraftStockExporter:
    def export(self, model) -> pd.DataFrame:
        history_frames = getattr(model, "_aircraft_history_frames", [])
        if not history_frames:
            return pd.DataFrame()
        return pd.concat(history_frames, ignore_index=True)


class AviationTechnologyExporter:
    def export(self, model) -> pd.DataFrame:
        aircraft_frame = AircraftStockExporter().export(model)
        if aircraft_frame.empty:
            return pd.DataFrame()

        aviation_frame = aircraft_frame.loc[aircraft_frame["sector_name"] == "aviation"].copy()
        if aviation_frame.empty:
            return pd.DataFrame()
        # ReFuelEU e-SAF (e-kerosene) blend energy: present once the fleet has
        # operated; guard the column so a pre-operation frame still aggregates.
        if "esaf_energy_consumption" not in aviation_frame.columns:
            aviation_frame["esaf_energy_consumption"] = 0.0
        if "refueleu_saf_consumption" not in aviation_frame.columns:
            aviation_frame["refueleu_saf_consumption"] = 0.0

        grouped = aviation_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
                "saf_pathway",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            aircraft_count=("aircraft_id", "count"),
            primary_energy_consumption=("primary_energy_consumption", "sum"),
            secondary_energy_consumption=("secondary_energy_consumption", "sum"),
            esaf_energy_consumption=("esaf_energy_consumption", "sum"),
            refueleu_saf_consumption=("refueleu_saf_consumption", "sum"),
            total_emission=("total_emission", "sum"),
            chargeable_emission=("chargeable_emission", "sum"),
        )
        return grouped.sort_values(
            ["year", "application_name", "operator_name", "segment", "current_technology"],
        ).reset_index(drop=True)


class AviationEnergyEmissionsExporter:
    def export(self, model) -> pd.DataFrame:
        technology_frame = AviationTechnologyExporter().export(model)
        if technology_frame.empty:
            return pd.DataFrame()

        grouped = technology_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
                "saf_pathway",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            primary_energy_consumption=("primary_energy_consumption", "sum"),
            secondary_energy_consumption=("secondary_energy_consumption", "sum"),
            esaf_energy_consumption=("esaf_energy_consumption", "sum"),
            refueleu_saf_consumption=("refueleu_saf_consumption", "sum"),
            total_emission=("total_emission", "sum"),
            chargeable_emission=("chargeable_emission", "sum"),
            aircraft_count=("aircraft_count", "sum"),
        )
        return grouped.sort_values(
            [
                "year",
                "application_name",
                "operator_name",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
            ],
        ).reset_index(drop=True)


class AviationInvestmentExporter:
    def export(self, model) -> pd.DataFrame:
        aircraft_frame = AircraftStockExporter().export(model)
        if aircraft_frame.empty:
            return pd.DataFrame()

        investment_year = pd.to_numeric(
            aircraft_frame["investment_year"],
            errors="coerce",
        )
        same_year_investment = investment_year.eq(aircraft_frame["year"])
        investment_frame = aircraft_frame.loc[
            (aircraft_frame["sector_name"] == "aviation")
            & investment_year.notna()
            & same_year_investment
            & (aircraft_frame["investment_cost_eur"] > 0.0),
        ].copy()
        if investment_frame.empty:
            return pd.DataFrame()

        grouped = investment_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            aircraft_count=("aircraft_id", "count"),
            investment_cost_eur=("investment_cost_eur", "sum"),
        )
        return grouped.sort_values(
            ["year", "application_name", "operator_name", "segment", "current_technology"],
        ).reset_index(drop=True)


class MaritimeTechnologyExporter:
    def export(self, model) -> pd.DataFrame:
        aircraft_frame = AircraftStockExporter().export(model)
        if aircraft_frame.empty:
            return pd.DataFrame()

        maritime_frame = aircraft_frame.loc[aircraft_frame["sector_name"] == "maritime"].copy()
        if maritime_frame.empty:
            return pd.DataFrame()
        if "fueleu_biofuel_consumption" not in maritime_frame.columns:
            maritime_frame["fueleu_biofuel_consumption"] = 0.0

        grouped = maritime_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
                "saf_pathway",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            vessel_count=("aircraft_id", "count"),
            primary_energy_consumption=("primary_energy_consumption", "sum"),
            secondary_energy_consumption=("secondary_energy_consumption", "sum"),
            fueleu_biofuel_consumption=("fueleu_biofuel_consumption", "sum"),
            total_emission=("total_emission", "sum"),
            chargeable_emission=("chargeable_emission", "sum"),
        )
        return grouped.sort_values(
            ["year", "application_name", "operator_name", "segment", "current_technology"],
        ).reset_index(drop=True)


class MaritimeEnergyEmissionsExporter:
    def export(self, model) -> pd.DataFrame:
        technology_frame = MaritimeTechnologyExporter().export(model)
        if technology_frame.empty:
            return pd.DataFrame()

        grouped = technology_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
                "saf_pathway",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            primary_energy_consumption=("primary_energy_consumption", "sum"),
            secondary_energy_consumption=("secondary_energy_consumption", "sum"),
            fueleu_biofuel_consumption=("fueleu_biofuel_consumption", "sum"),
            total_emission=("total_emission", "sum"),
            chargeable_emission=("chargeable_emission", "sum"),
            vessel_count=("vessel_count", "sum"),
        )
        return grouped.sort_values(
            [
                "year",
                "application_name",
                "operator_name",
                "segment",
                "current_technology",
                "primary_energy_carrier",
                "secondary_energy_carrier",
            ],
        ).reset_index(drop=True)


class MaritimeInvestmentExporter:
    def export(self, model) -> pd.DataFrame:
        aircraft_frame = AircraftStockExporter().export(model)
        if aircraft_frame.empty:
            return pd.DataFrame()

        investment_year = pd.to_numeric(
            aircraft_frame["investment_year"],
            errors="coerce",
        )
        same_year_investment = investment_year.eq(aircraft_frame["year"])
        investment_frame = aircraft_frame.loc[
            (aircraft_frame["sector_name"] == "maritime")
            & investment_year.notna()
            & same_year_investment
            & (aircraft_frame["investment_cost_eur"] > 0.0),
        ].copy()
        if investment_frame.empty:
            return pd.DataFrame()

        grouped = investment_frame.groupby(
            [
                "year",
                "application_name",
                "operator_name",
                "operator_country",
                "segment",
                "current_technology",
            ],
            dropna=False,
            as_index=False,
        ).agg(
            vessel_count=("aircraft_id", "count"),
            investment_cost_eur=("investment_cost_eur", "sum"),
        )
        return grouped.sort_values(
            ["year", "application_name", "operator_name", "segment", "current_technology"],
        ).reset_index(drop=True)


class DetailedOutputWriter:
    def export(self, model, output_dir: Path) -> None:
        output_dir.mkdir(parents=True, exist_ok=True)
        detail_frames = {
            "agents.csv": model.to_agent_frame(),
            "aircraft.csv": AircraftStockExporter().export(model),
            "aviation_technology.csv": AviationTechnologyExporter().export(model),
            "aviation_energy_emissions.csv": AviationEnergyEmissionsExporter().export(model),
            "aviation_investments.csv": AviationInvestmentExporter().export(model),
            "aviation_robust_frontier.csv": model.to_aviation_robust_frontier_frame(),
            "maritime_technology.csv": MaritimeTechnologyExporter().export(model),
            "maritime_energy_emissions.csv": MaritimeEnergyEmissionsExporter().export(model),
            "maritime_investments.csv": MaritimeInvestmentExporter().export(model),
            "maritime_robust_frontier.csv": model.to_maritime_robust_frontier_frame(),
            "ambiguity_probability_bounds.csv": model.to_ambiguity_probability_bounds_frame(),
            "ambiguity_decision_scores.csv": model.to_ambiguity_decision_scores_frame(),
            "ambiguity_worst_case_probabilities.csv": (
                model.to_ambiguity_worst_case_probabilities_frame()
            ),
            "selected_ambiguity_aware_decisions.csv": (
                model.to_selected_ambiguity_decisions_frame()
            ),
            "ambiguity_excluded_candidates.csv": model.to_ambiguity_excluded_candidates_frame(),
        }
        for filename, dataframe in detail_frames.items():
            if dataframe.empty:
                continue
            dataframe.to_csv(output_dir / filename, index=False)

    def export_ambiguity_excluded_candidates(
        self,
        excluded_candidates: pd.DataFrame,
        output_dir: Path,
    ) -> None:
        if excluded_candidates.empty:
            return
        output_dir.mkdir(parents=True, exist_ok=True)
        excluded_candidates.to_csv(output_dir / "ambiguity_excluded_candidates.csv", index=False)
