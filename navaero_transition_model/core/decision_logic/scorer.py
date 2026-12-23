from __future__ import annotations

import pandas as pd

from navaero_transition_model.core.decision_logic.base import (
    ship_capex,
    CandidateEvaluation,
    OperationMetrics,
    clamp,
    clean_scope_value,
)


class NATMDecisionScorer:
    """Shared per-year replacement/growth/selection orchestration for every sector.

    Mirrors AURIS's split between a generic `AURISDecisionScorer` and small
    sector-specific plant classes: this mixin holds everything that is
    mechanically identical across aviation and maritime, passenger and cargo
    (which asset is due, how growth is sized against demand, how a candidate
    technology is ranked, how continue-vs-invest-vs-planned is decided). The
    genuinely different math per sector (revenue formulas, extra operating
    cost lines, environmental-utility/pollutant models) stays on each sector's
    own `Legacy*Logic` class, called here through a small set of hooks:

    - `_compute_revenue(agent, asset, technology_row, year)`
    - `_additional_operating_costs(revenue, technology_row)`
    - `_asset_capacity(agent, asset, technology_row, year)`
    - `_segment_capacity(agent, segment, year)`
    - `_allocated_demand(agent, segment, year)`
    - `_apply_technology(agent, row_index, technology_row, evaluation, year, *, action="invest")`
    - `_continue_operation(agent, row_index, evaluation, year)`
    - `_payback_year_fallback(life_time, max_npv_year)`

    plus four methods that are already uniformly named across every sector
    and are called directly with no adapter needed: `annual_operation_metrics`,
    `environmental_utility`, `is_candidate_available`, `current_clean_fuel_subsidy`.
    """

    def step(self, agent, year: int) -> None:
        agent.fleet.reset_actions()
        replacement_rows = self.replacement_row_indices(agent, year)
        agent.update_existing_fleet(year, excluded_indices=set(replacement_rows))
        self._replace_due_assets(agent, year, replacement_rows=replacement_rows)
        self._add_growth_assets(agent, year)

    def replacement_row_indices(self, agent, year: int) -> list[int]:
        clean_fuel_subsidy = self.current_clean_fuel_subsidy(agent)
        sector_signal = getattr(agent.model.current_policy_signal, agent.sector_name)
        acceleration_window = int((sector_signal.adoption_mandate + clean_fuel_subsidy) * 5)
        timing = agent.model.scenario.investment_timing
        due_rows = agent.fleet.due_replacement_indices(
            year,
            acceleration_window=acceleration_window,
            minimum_holding_period=timing.minimum_holding_period,
            allow_early_replacement=timing.allow_early_replacement,
            step_years=timing.step_years,
            start_year=agent.model.scenario.start_year,
        )
        planned_rows = agent.fleet.planned_investment_row_indices(year)
        if not planned_rows:
            return due_rows
        combined_rows = list(due_rows)
        for row_index in planned_rows:
            if row_index not in combined_rows:
                combined_rows.append(row_index)
        return combined_rows

    def _replace_due_assets(
        self,
        agent,
        year: int,
        *,
        replacement_rows: list[int] | None = None,
    ) -> None:
        rows_to_replace = (
            self.replacement_row_indices(agent, year)
            if replacement_rows is None
            else replacement_rows
        )
        planned_rows = set(agent.fleet.planned_investment_row_indices(year))
        for row_index in rows_to_replace:
            asset = agent.fleet.frame.loc[row_index]
            technology_row, evaluation, action = self._select_technology_for_asset(
                agent,
                asset,
                year,
                initial_ets_balance=agent.remaining_ets_allowance,
                row_index=row_index,
            )
            if action == "continue_current":
                self._continue_operation(agent, row_index, evaluation, year)
                continue
            if row_index in planned_rows:
                action = "planned_investment"
            self._apply_technology(
                agent,
                row_index,
                technology_row,
                evaluation,
                year,
                action=action,
            )

    def _select_technology_for_asset(
        self,
        agent,
        asset: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
        *,
        row_index: int | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation, str]:
        is_planned = row_index is not None and not agent.fleet.planned_technology_choices(
            row_index,
            year,
        ).empty
        candidates = (
            agent.fleet.planned_technology_choices(row_index, year)
            if is_planned
            else agent.candidate_technology_rows(asset)
        )

        evaluations: list[tuple[pd.Series, CandidateEvaluation, str]] = []
        for _, technology_row in candidates.iterrows():
            if not self.is_candidate_available(
                agent,
                technology_row,
                year,
                str(asset["segment"]),
            ):
                continue
            evaluation = self.calc_payback_year(
                agent,
                asset,
                technology_row,
                year,
                initial_ets_balance,
            )
            evaluations.append((technology_row, evaluation, "invest"))

        if (
            not is_planned
            and row_index is not None
            and agent.model.scenario.investment_timing.include_continue_option
            and int(asset["replacement_year"]) - year > 0
        ):
            current_row = agent.technology_row(
                technology_name=str(asset["current_technology"]),
            )
            continue_evaluation = self.evaluate_continue_current(
                agent,
                asset,
                year,
                initial_ets_balance,
            )
            evaluations.append((current_row, continue_evaluation, "continue_current"))

        if not evaluations:
            current_row = agent.technology_row(
                technology_name=str(asset["current_technology"]),
            )
            return (
                current_row,
                self.calc_payback_year(
                    agent,
                    asset,
                    current_row,
                    year,
                    initial_ets_balance,
                ),
                "invest",
            )

        # `total_utility`'s economic axis is clamp()ed to 1.0, so a fast enough
        # payback (common with real revenue figures) ties `invest` with
        # `continue_current`'s fixed 1.0. Break ties with net_present_value,
        # the un-clamped economic ground truth, rather than insertion order.
        evaluations.sort(
            key=lambda item: (item[1].total_utility, item[1].net_present_value),
            reverse=True,
        )
        return evaluations[0]

    def _add_growth_assets(self, agent, year: int) -> None:
        next_asset_id = agent.fleet.next_aircraft_id()
        for segment in sorted(agent.fleet.frame["segment"].dropna().unique()):
            template = agent.segment_template(str(segment))
            if template is None:
                continue

            allocated_demand = self._allocated_demand(agent, str(segment), year)
            segment_capacity = self._segment_capacity(agent, str(segment), year)
            # Demand is derived as national_demand * operator_market_share, a
            # division-then-remultiplication round trip that can leave a
            # floating-point-noise-level residual (relative ~1e-16) even when
            # demand and capacity are meant to be exactly equal. At real-world,
            # multi-billion-scale magnitudes that noise floor is well above
            # zero, so a strict `> 0` check would spuriously add a whole extra
            # aircraft over a gap with no economic meaning.
            noise_floor = max(abs(allocated_demand), abs(segment_capacity)) * 1e-9
            residual_demand_gap = max(allocated_demand - segment_capacity, 0.0)
            if residual_demand_gap <= noise_floor:
                continue

            planned_rows = agent.planned_delivery_rows(str(segment), year)
            if not planned_rows.empty:
                planned_rows = planned_rows.assign(
                    _technology_specific=planned_rows["technology_name"]
                    .fillna("")
                    .astype(str)
                    .str.strip()
                    .ne(""),
                ).sort_values(
                    by=["_technology_specific", "technology_name"],
                    ascending=[False, True],
                    kind="stable",
                )

            for _, planned_delivery in planned_rows.iterrows():
                delivery_count = max(int(round(float(planned_delivery["value"]))), 0)
                if delivery_count == 0:
                    continue

                forced_technology_name = clean_scope_value(
                    planned_delivery.get("technology_name", ""),
                )
                for _ in range(delivery_count):
                    technology_row, evaluation = self._growth_addition_choice(
                        agent,
                        template,
                        year,
                        forced_technology_name=forced_technology_name or None,
                    )
                    new_row_index = agent.fleet.add_aircraft_from_template(
                        template,
                        next_aircraft_id=next_asset_id,
                    )
                    self._apply_technology(agent, new_row_index, technology_row, evaluation, year)
                    added_capacity = self._asset_capacity(
                        agent,
                        agent.fleet.frame.loc[new_row_index],
                        technology_row,
                        year,
                    )
                    residual_demand_gap = max(residual_demand_gap - added_capacity, 0.0)
                    next_asset_id += 1
                    if residual_demand_gap <= 0.0:
                        break
                if residual_demand_gap <= 0.0:
                    break

            if residual_demand_gap <= 0.0:
                continue

            segment_rows = agent.fleet.frame.loc[agent.fleet.frame["segment"] == segment]
            max_endogenous_additions = max(len(segment_rows) * 4, 10)
            additions_made = 0
            while residual_demand_gap > 0.0 and additions_made < max_endogenous_additions:
                technology_row, evaluation = self._growth_addition_choice(agent, template, year)
                new_row_index = agent.fleet.add_aircraft_from_template(
                    template,
                    next_aircraft_id=next_asset_id,
                )
                self._apply_technology(agent, new_row_index, technology_row, evaluation, year)
                added_capacity = self._asset_capacity(
                    agent,
                    agent.fleet.frame.loc[new_row_index],
                    technology_row,
                    year,
                )
                if added_capacity <= 0.0:
                    break
                residual_demand_gap = max(residual_demand_gap - added_capacity, 0.0)
                next_asset_id += 1
                additions_made += 1

    def _growth_addition_choice(
        self,
        agent,
        template: pd.Series,
        year: int,
        *,
        forced_technology_name: str | None = None,
    ) -> tuple[pd.Series, CandidateEvaluation]:
        if forced_technology_name:
            technology_row = agent.technology_row(technology_name=forced_technology_name)
            evaluation = self.calc_payback_year(
                agent,
                template,
                technology_row,
                year,
                initial_ets_balance=agent.remaining_ets_allowance,
            )
            return technology_row, evaluation

        technology_row, evaluation, _action = self._select_technology_for_asset(
            agent,
            template,
            year,
            initial_ets_balance=agent.remaining_ets_allowance,
        )
        return technology_row, evaluation

    def calc_payback_year(
        self,
        agent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
    ) -> CandidateEvaluation:
        life_time = max(int(technology_row["lifetime_years"]), 1)
        dynamic_price_index = agent.scenario_value(
            "technology_dynamic_price_index",
            year,
            segment=clean_scope_value(asset["segment"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=0.0,
        )
        # `capex_multiplier` composes with `technology_dynamic_price_index` rather than
        # replacing it: the two are independent, additive-vs-multiplicative knobs, not
        # competing sources of the same value. `agent.scenario_value` already resolves
        # the most-specific matching scenario row (technology+segment, then less
        # specific, then a blank-scope wildcard row) before falling back to `default`,
        # which is the technology-specific -> generic -> default fallback chain.
        capex_multiplier = agent.scenario_value(
            "capex_multiplier",
            year,
            segment=clean_scope_value(asset["segment"]),
            technology_name=clean_scope_value(technology_row["technology_name"]),
            default=1.0,
        )
        asset_price = (
            ship_capex(technology_row, asset)
            * (1.0 + float(dynamic_price_index))
            * float(capex_multiplier)
        )
        depreciation_cost = float(technology_row["depreciation_cost_share"]) * asset_price
        interest_rate = float(technology_row["payback_interest_rate"])

        # By default (residual_value_method="none"), cash flows are projected over the
        # technology's full nominal lifetime regardless of the model horizon, matching
        # today's behavior exactly. Opting into straight_line_remaining_life truncates
        # the projection at the horizon and credits back the unused CAPEX life instead of
        # the full-lifetime salvage value.
        residual_value_method = agent.model.scenario.investment_timing.residual_value_method
        horizon_periods = max(agent.model.scenario.end_year - year + 1, 0)
        if residual_value_method == "straight_line_remaining_life" and horizon_periods < life_time:
            evaluated_periods = horizon_periods
            residual_value = asset_price * (life_time - evaluated_periods) / life_time
        else:
            evaluated_periods = life_time
            residual_value = max(asset_price - (depreciation_cost * life_time), 0.0)

        total_costs: list[float] = []
        revenues: list[float] = []
        first_year_metrics: OperationMetrics | None = None
        for offset in range(evaluated_periods):
            future_year = min(year + offset, agent.model.scenario.end_year)
            operation_metrics = self.annual_operation_metrics(
                agent,
                asset,
                technology_row,
                future_year,
                initial_ets_balance if offset == 0 else None,
            )
            if offset == 0:
                first_year_metrics = operation_metrics
            if agent.model.scenario.investment_timing.cashflow_mode == "direct_net_operating_cost":
                revenue, net_operating_cost = self._resolve_direct_cashflow(
                    agent,
                    asset,
                    technology_row,
                    future_year,
                )
                # Capital enters the NPV once, as the upfront `-asset_price` outlay
                # (see `npv = -asset_price` below). Depreciation is a non-cash
                # accounting allocation and is deliberately NOT added to the cash
                # flow again here: including both double-counts capital in a DCF.
                total_costs.append(net_operating_cost)
            else:
                revenue = self._compute_revenue(agent, asset, technology_row, future_year)
                additional_costs = self._additional_operating_costs(revenue, technology_row, asset)
                total_costs.append(
                    operation_metrics.total_cost + additional_costs,
                )
            revenues.append(revenue)

        npv = -asset_price
        payback_year = life_time
        max_npv = float("-inf")
        max_npv_year = life_time - 1
        paid_back = False
        for offset, (revenue, cost) in enumerate(zip(revenues, total_costs, strict=False), start=1):
            npv += (revenue - cost) / ((1.0 + interest_rate) ** offset)
            if npv > max_npv:
                max_npv = npv
                max_npv_year = offset - 1
            if not paid_back and npv > 0:
                # Record the payback year for the diagnostic economic-utility axis,
                # but DO NOT stop accumulating. `net_present_value` must be the
                # full-horizon NPV; truncating the sum at payback made the NPV-based
                # robust selection conflate payback timing with lifetime value and
                # (because the truncation point differs per candidate) produced
                # candidate-specific distortions rather than a comparable NPV.
                payback_year = offset - 1
                paid_back = True
        if not paid_back:
            payback_year = self._payback_year_fallback(life_time, max_npv_year)
        npv += residual_value / ((1.0 + interest_rate) ** evaluated_periods)

        economic_utility = clamp(((life_time + 1) - payback_year) / max(life_time, 1), 0.0, 1.0)
        environmental_utility = self.environmental_utility(technology_row)
        technology_name = str(technology_row["technology_name"])
        if first_year_metrics is None:
            first_year_metrics = self.annual_operation_metrics(
                agent,
                asset,
                technology_row,
                year,
                initial_ets_balance,
            )
        policy_bonus = 0.0
        if not agent.technology_catalog.is_conventional_row(technology_row):
            sector_signal = getattr(agent.model.current_policy_signal, agent.sector_name)
            policy_bonus = (
                0.08 * self.current_clean_fuel_subsidy(agent)
                + 0.06 * sector_signal.adoption_mandate
            )

        total_utility = (
            economic_utility * agent.operator_economic_weight
            + environmental_utility * agent.operator_environmental_weight
            + policy_bonus
        )
        mean_total_cost = sum(total_costs) / max(len(total_costs), 1)
        mean_operation_cost = sum(
            revenue - (revenue - cost + depreciation_cost)
            for revenue, cost in zip(revenues, total_costs, strict=False)
        ) / max(len(total_costs), 1)
        return CandidateEvaluation(
            technology_name=technology_name,
            total_utility=total_utility,
            economic_utility=economic_utility,
            environmental_utility=environmental_utility,
            payback_year=payback_year,
            total_emission=first_year_metrics.total_emission,
            primary_energy_quantity=first_year_metrics.primary_energy_quantity,
            secondary_energy_quantity=first_year_metrics.secondary_energy_quantity,
            esaf_energy_quantity=first_year_metrics.esaf_energy_quantity,
            fueleu_biofuel_quantity=first_year_metrics.fueleu_biofuel_quantity,
            refueleu_saf_quantity=first_year_metrics.refueleu_saf_quantity,
            chargeable_emission=first_year_metrics.chargeable_emission,
            remaining_ets_allowance=first_year_metrics.remaining_ets_allowance,
            current_year_operating_cost=first_year_metrics.total_cost,
            effective_conventional_cost=mean_total_cost,
            effective_alternative_cost=mean_operation_cost,
            net_present_value=npv,
        )

    def evaluate_continue_current(
        self,
        agent,
        asset: pd.Series,
        year: int,
        initial_ets_balance: float | None = None,
    ) -> CandidateEvaluation:
        """Evaluate keeping the asset on its current technology.

        Mirrors `calc_payback_year` and shares its horizon: the asset is operated
        for its remaining life and then replaced like-for-like with the same
        technology when it retires, so that "continue" and "invest" are appraised
        over the same number of years and "continue" is charged for the replacement
        its end of life forces. The existing asset's own historical capital is sunk;
        the only capital charged is that forced like-for-like replacement.
        """
        technology_row = agent.technology_row(str(asset["current_technology"]))
        life_time = max(int(technology_row["lifetime_years"]), 1)
        remaining_lifetime = max(int(asset["replacement_year"]) - year, 0)
        end_year = agent.model.scenario.end_year
        residual_value_method = agent.model.scenario.investment_timing.residual_value_method
        # Horizon consistency with calc_payback_year: continuing is appraised over the
        # same horizon a fresh investment would use (the technology lifetime, or the
        # model horizon under straight_line_remaining_life), not merely the asset's
        # remaining life. All technologies share one lifetime, so the invest candidates
        # are already mutually horizon-consistent; appraising continue over that same
        # horizon -- and charging it for the forced replacement below -- removes the
        # unequal-lives bias that otherwise made deferral look artificially cheap.
        if residual_value_method == "straight_line_remaining_life":
            horizon_periods = max(end_year - year + 1, 0)
            evaluated_periods = min(life_time, horizon_periods)
        else:
            evaluated_periods = life_time

        total_costs: list[float] = []
        revenues: list[float] = []
        first_year_metrics: OperationMetrics | None = None
        for offset in range(evaluated_periods):
            future_year = min(year + offset, agent.model.scenario.end_year)
            operation_metrics = self.annual_operation_metrics(
                agent,
                asset,
                technology_row,
                future_year,
                initial_ets_balance if offset == 0 else None,
            )
            if offset == 0:
                first_year_metrics = operation_metrics
            if agent.model.scenario.investment_timing.cashflow_mode == "direct_net_operating_cost":
                revenue, net_operating_cost = self._resolve_direct_cashflow(
                    agent,
                    asset,
                    technology_row,
                    future_year,
                )
                total_costs.append(net_operating_cost)
            else:
                revenue = self._compute_revenue(agent, asset, technology_row, future_year)
                additional_costs = self._additional_operating_costs(revenue, technology_row, asset)
                total_costs.append(operation_metrics.total_cost + additional_costs)
            revenues.append(revenue)

        interest_rate = float(technology_row["payback_interest_rate"])
        npv = 0.0
        for offset, (revenue, cost) in enumerate(zip(revenues, total_costs, strict=False), start=1):
            npv += (revenue - cost) / ((1.0 + interest_rate) ** offset)

        # The asset's retirement inside the appraisal horizon forces a like-for-like
        # replacement: charge its capital cost at the retirement year and credit back
        # the undepreciated book value it still carries at the horizon, exactly as a
        # fresh investment is treated in calc_payback_year. Without this, continuing was
        # appraised over a shorter horizon than investing and never paid for the
        # replacement it makes unavoidable, so deferral was systematically understated.
        if 0 <= remaining_lifetime < evaluated_periods:
            replacement_year = min(year + remaining_lifetime, end_year)
            replacement_dpi = agent.scenario_value(
                "technology_dynamic_price_index",
                replacement_year,
                segment=clean_scope_value(asset["segment"]),
                technology_name=clean_scope_value(technology_row["technology_name"]),
                default=0.0,
            )
            replacement_mult = agent.scenario_value(
                "capex_multiplier",
                replacement_year,
                segment=clean_scope_value(asset["segment"]),
                technology_name=clean_scope_value(technology_row["technology_name"]),
                default=1.0,
            )
            replacement_capex = (
                ship_capex(technology_row, asset)
                * (1.0 + float(replacement_dpi))
                * float(replacement_mult)
            )
            unused_fraction = (
                max(life_time - (evaluated_periods - remaining_lifetime), 0) / life_time
            )
            npv -= replacement_capex / ((1.0 + interest_rate) ** remaining_lifetime)
            npv += (replacement_capex * unused_fraction) / (
                (1.0 + interest_rate) ** evaluated_periods
            )

        # No upfront capex was spent, so there is no capital to pay back: continuing is
        # always scored as maximally payback-efficient on the economic axis. Whether
        # continuing is actually cash-flow positive still shows up in `net_present_value`,
        # which the ambiguity-aware NPV-based selection uses directly.
        economic_utility = 1.0
        environmental_utility = self.environmental_utility(technology_row)
        technology_name = str(technology_row["technology_name"])
        if first_year_metrics is None:
            first_year_metrics = self.annual_operation_metrics(
                agent,
                asset,
                technology_row,
                year,
                initial_ets_balance,
            )
        policy_bonus = 0.0
        if not agent.technology_catalog.is_conventional_row(technology_row):
            sector_signal = getattr(agent.model.current_policy_signal, agent.sector_name)
            policy_bonus = (
                0.08 * self.current_clean_fuel_subsidy(agent)
                + 0.06 * sector_signal.adoption_mandate
            )
        total_utility = (
            economic_utility * agent.operator_economic_weight
            + environmental_utility * agent.operator_environmental_weight
            + policy_bonus
        )
        mean_total_cost = sum(total_costs) / max(len(total_costs), 1)
        mean_operation_cost = sum(
            revenue - (revenue - cost) for revenue, cost in zip(revenues, total_costs, strict=False)
        ) / max(len(total_costs), 1)
        return CandidateEvaluation(
            technology_name=technology_name,
            total_utility=total_utility,
            economic_utility=economic_utility,
            environmental_utility=environmental_utility,
            payback_year=0,
            total_emission=first_year_metrics.total_emission,
            primary_energy_quantity=first_year_metrics.primary_energy_quantity,
            secondary_energy_quantity=first_year_metrics.secondary_energy_quantity,
            esaf_energy_quantity=first_year_metrics.esaf_energy_quantity,
            fueleu_biofuel_quantity=first_year_metrics.fueleu_biofuel_quantity,
            refueleu_saf_quantity=first_year_metrics.refueleu_saf_quantity,
            chargeable_emission=first_year_metrics.chargeable_emission,
            remaining_ets_allowance=first_year_metrics.remaining_ets_allowance,
            current_year_operating_cost=first_year_metrics.total_cost,
            effective_conventional_cost=mean_total_cost,
            effective_alternative_cost=mean_operation_cost,
            net_present_value=npv,
        )

    def _resolve_direct_cashflow(
        self,
        agent,
        asset: pd.Series,
        technology_row: pd.Series,
        year: int,
    ) -> tuple[float, float]:
        """Look up one period's (revenue, net_operating_cost) for direct-mode cashflow.

        Mirrors AURIS's `direct_net_operating_cost` cashflow mode: instead of
        computing revenue and cost through each sector's component methods
        (`_compute_revenue`/`_additional_operating_costs`/`annual_operation_metrics`),
        read one scenario-table parameter for the whole period's net operating cost,
        and optionally a separate revenue parameter. If no revenue parameter is
        configured, revenue is 0 and the cashflow is pure cost, same as AURIS.
        """
        timing = agent.model.scenario.investment_timing
        segment = clean_scope_value(asset["segment"])
        technology_name = clean_scope_value(technology_row["technology_name"])
        net_operating_cost = agent.scenario_value(
            timing.direct_net_operating_cost_parameter,
            year,
            segment=segment,
            technology_name=technology_name,
            default=None,
        )
        if net_operating_cost is None:
            parameter_name = timing.direct_net_operating_cost_parameter
            raise ValueError(
                "No scenario value found for investment_timing."
                f"direct_net_operating_cost_parameter='{parameter_name}' "
                f"in sector '{agent.sector_name}', segment '{segment}', "
                f"technology '{technology_name}', year {year}",
            )
        if timing.direct_revenue_parameter:
            revenue = agent.scenario_value(
                timing.direct_revenue_parameter,
                year,
                segment=segment,
                technology_name=technology_name,
                default=None,
            )
            if revenue is None:
                raise ValueError(
                    "No scenario value found for investment_timing."
                    f"direct_revenue_parameter='{timing.direct_revenue_parameter}' "
                    f"in sector '{agent.sector_name}', segment '{segment}', "
                    f"technology '{technology_name}', year {year}",
                )
        else:
            revenue = 0.0
        return float(revenue), float(net_operating_cost)

    def _payback_year_fallback(self, life_time: int, max_npv_year: int) -> int:
        """Payback year to use when NPV never turns positive within the horizon.

        The default (used by every sector except maritime passenger) is the
        conservative `life_time` (worst case: never pays back). Overridden by
        `LegacyWeightedUtilityMaritimePassengerLogic` to use the best-NPV year
        seen instead, matching that sector's existing, deliberately different
        formula exactly.
        """
        del max_npv_year
        return life_time
