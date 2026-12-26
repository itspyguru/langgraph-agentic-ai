"""ep02: the hand-wired graph, with the one model call (parse) replaced by a fixed answer."""
import pytest

import trip_graph
from trip_graph import TripRequest


class FixedParser:
    def __init__(self, trip):
        self.trip = trip

    def invoke(self, messages, config=None):
        return self.trip


@pytest.mark.parametrize("trip, last_step", [
    (TripRequest(traveller_id="TR-05", origin="MAA", dest="GOI", date="2027-02-09"), "email"),
    (TripRequest(traveller_id="TR-06", origin="HYD", dest="CCU", date="2027-02-04"), "no_flights"),
    (TripRequest(traveller_id="TR-04", origin="PNQ", dest="DEL", date="2027-02-12", cabin="business"),
     "nothing_allowed"),
    (TripRequest(traveller_id="TR-02", origin="DEL", dest="BOM", date="2027-02-05", time_of_day="morning"),
     "ask_manager"),
])
def test_every_route(monkeypatch, trip, last_step):
    monkeypatch.setattr(trip_graph, "parser", FixedParser(trip))
    state, meter = trip_graph.run("any message")
    assert state["steps"][-1] == last_step


def test_pick_takes_cheapest_allowed_morning_fare():
    state = {
        "trip": {"traveller_id": "TR-02", "cabin": "economy", "time_of_day": "evening"},
        "options": trip_graph.tools.search_flights("DEL", "BOM", "2027-02-09")["flights"],
    }
    choice = trip_graph.pick(state)["choice"]
    assert choice["flight_id"] == "SG-102"
    assert choice["fare_class"] == "saver"


def test_graph_has_every_node():
    nodes = set(trip_graph.graph.get_graph().nodes)
    assert {"parse", "search", "pick", "hold", "pay", "email", "ask_manager"} <= nodes
