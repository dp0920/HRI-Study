import pytest
from fastapi.testclient import TestClient

from webui.backends import make_fake_backends
from webui.log import LogBus
from webui.results import ResultsStore
from webui.server import create_app
from webui.sphero import SpheroService
from webui.state import AppState
from webui.study import Study
from webui.tracker import SpheroTracker

from test_sphero import FakeBolt


@pytest.fixture
def client(tmp_path):
    frames, head = make_fake_backends()
    log = LogBus()
    state = AppState(frames.size(), head, log)
    sphero = SpheroService(log, factory=FakeBolt)
    study = Study(state, sphero, SpheroTracker(frames), log, out_dir=tmp_path)
    app = create_app(state, frames, log, sphero=sphero, out_dir=tmp_path, study=study,
                     results=ResultsStore(tmp_path / "results", log))
    c = TestClient(app)
    c.tmp = tmp_path
    return c


def next_state(ws, check=lambda s: True):
    """The next state message that passes check."""
    for _ in range(50):
        msg = ws.receive_json()
        if msg["type"] == "state" and check(msg["state"]):
            return msg["state"]
    raise AssertionError("no such state")


def command(ws, name, **args):
    ws.send_json({"type": "command", "name": name, **args})


def test_the_page_and_video_load(client):
    assert "app.js" in client.get("/").text
    jpeg = client.get("/video.mjpg?limit=1").content.split(b"\r\n\r\n", 1)[1]
    assert jpeg[:2] == b"\xff\xd8"


def test_the_page_gets_the_state_and_can_tilt_the_head(client):
    with client.websocket_connect("/ws") as ws:
        first = next_state(ws)
        assert first["maze"]["segments"] and first["sphero"]["status"] == "disconnected"
        command(ws, "tilt_down")
        assert next_state(ws)["prompt"]


def test_a_bad_message_is_logged_not_fatal(client):
    with client.websocket_connect("/ws") as ws:
        ws.send_text("not json")
        for _ in range(50):
            if ws.receive_json().get("level") == "error":
                break
        command(ws, "maze", id=2)
        assert next_state(ws, lambda s: s["bank"]["id"] == 2)


def test_connect_the_sphero(client):
    with client.websocket_connect("/ws") as ws:
        command(ws, "sphero_connect", toy="sb-69f1")
        assert next_state(ws, lambda s: s["sphero"]["status"] == "connected")["sphero"]["battery"] == 87


def test_start_and_end_a_trial(client):
    with client.websocket_connect("/ws") as ws:
        command(ws, "trial_start", participant="P1", condition="audio")
        assert next_state(ws, lambda s: s["study"]["running"])
        command(ws, "trial_end")
        assert next_state(ws, lambda s: not s["study"]["running"])["study"]["trials"][0]["reason"] == "ended"
    assert (client.tmp / "logs" / "P1.csv").exists()


def test_forms_need_a_session_first(client):
    assert client.post("/api/survey", json={"part": "A", "answers": {}}).status_code == 400
    with client.websocket_connect("/ws") as ws:
        command(ws, "session_start", participant="P1", order=1)
        next_state(ws, lambda s: s["survey"]["participant"] == "P1")
    r = client.post("/api/survey", json={"part": "A", "answers": {}})
    assert r.status_code == 422 and "age" in r.json()["errors"]
