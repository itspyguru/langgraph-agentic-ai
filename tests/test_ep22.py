"""ep22: the deployed API. A booking paused for approval survives a new process (a new pool and graph)."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import booking_flow
import budget
import ledger
import service
import trip_graph
from fake_llm import ScriptedModel
from test_ep02 import FixedParser
from test_ep04 import needs_postgres
from trip_graph import TripRequest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def scripted(monkeypatch):
    trip = TripRequest(traveller_id="TR-05", origin="MAA", dest="GOI", date="2027-02-09")
    monkeypatch.setattr(trip_graph, "parser", FixedParser(trip))
    monkeypatch.setattr(booking_flow, "confirm_model", ScriptedModel(replies=["You're booked!"] * 3))
    monkeypatch.setattr(budget, "guard", lambda: 0.0)


@needs_postgres
def test_a_paused_booking_survives_a_new_process(scripted, monkeypatch):
    with TestClient(service.app) as client:
        started = client.post("/bookings", json={"request": "Kavya to Goa"}).json()
        assert started["status"] == "waiting_for_approval"
        assert started["question"]["flight_id"] == "JG-185"
    monkeypatch.setattr(service, "bookings", service.Bookings())     # "the container restarted"
    with TestClient(service.app) as client:
        assert client.get(f"/bookings/{started['id']}").json()["status"] == "waiting_for_approval"
        done = client.post(f"/bookings/{started['id']}/decision", json={"action": "approve"}).json()
        assert done["status"] == "done"
        assert done["payment"]["amount"] == 3160
        assert client.post(f"/bookings/{started['id']}/decision", json={"action": "approve"}).status_code == 409
        assert client.get("/bookings/bk-nope").status_code == 404
    assert len(ledger.holds_for(started["id"])) == 1


def test_the_image_never_gets_the_env_file_and_runs_as_non_root():
    ignore = (ROOT / ".dockerignore").read_text().splitlines()
    assert "*" in ignore
    assert not any(line.strip() in ("!.env", "!*") for line in ignore)
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "USER yatra" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert ".env" not in dockerfile.replace("# ", "")


def test_app_requirements_use_the_same_pins():
    def pins(name):
        found = {}
        for line in (ROOT / name).read_text().splitlines():
            if "==" in line and not line.startswith("#"):
                package, version = line.split(";")[0].strip().split("==")
                found[package] = version
        return found
    full = pins("requirements.txt")
    app = pins("requirements-app.txt")
    assert "torch" not in app
    for package, version in app.items():
        assert full[package] == version


def test_sigterm_drains_before_the_previous_handler(monkeypatch):
    import signal

    import app as app_module
    calls = []
    monkeypatch.setattr(signal, "getsignal", lambda number: lambda signum, frame: calls.append("uvicorn"))
    installed = {}
    monkeypatch.setattr(signal, "signal", lambda number, handler: installed.setdefault("handler", handler))
    app_module.chain_sigterm([lambda: calls.append("drain")])
    installed["handler"](signal.SIGTERM, None)
    assert calls == ["drain", "uvicorn"]
