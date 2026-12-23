from __future__ import annotations

from types import SimpleNamespace

import pytest

from navaero_transition_model.core.agent_types.aviation_cargo_airline import (
    AviationCargoAirlineAgent,
)
from navaero_transition_model.core.agent_types.aviation_passenger_airline import (
    AviationPassengerAirlineAgent,
)
from navaero_transition_model.core.agent_types.maritime_cargo_shipline import (
    MaritimeCargoShiplineAgent,
)

DEMAND = {"high": 80.0, "low": 40.0}


@pytest.mark.parametrize(
    ("agent_class", "quantity"),
    [
        (AviationPassengerAirlineAgent, "passenger_km"),
        (AviationCargoAirlineAgent, "freight_tonne_km"),
        (MaritimeCargoShiplineAgent, "freight_tonne_km"),
    ],
)
@pytest.mark.parametrize("order", [("high", "low"), ("low", "high")])
def test_utilization_factor_follows_the_active_pathway(agent_class, quantity, order):
    """A factor computed for one pathway must not be reused for another one."""
    agent = SimpleNamespace(_active_decision_scenario_id=None)
    setattr(agent, f"segment_{quantity}_capacity", lambda segment, year: 100.0)
    setattr(
        agent,
        f"allocated_{quantity}",
        lambda segment, year: DEMAND[agent._active_decision_scenario_id],
    )
    for pathway in (*order, *order):
        agent._active_decision_scenario_id = pathway
        factor = agent_class.segment_utilization_factor(agent, "long", 2040)
        assert factor == pytest.approx(DEMAND[pathway] / 100.0)
