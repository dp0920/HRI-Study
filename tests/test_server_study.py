import pytest
from fastapi.testclient import TestClient

from webui import config
from webui.backends import make_fake_backends
from webui.log import LogBus
from webui.server import create_app
from webui.sphero import SpheroService
from webui.state import AppState
from webui.study import Study

from test_server import calibrate, is_state, wait_for
from test_sphero import FakeBolt
from test_study import FakeTracker, open_maze


@pytest.fixture
def rig(tmp_path):
    frames, head = make_fake_backends(1920, 1080)
    log = LogBus()
    state = AppState(frames.size(), head, log)
    state.start()
    made = []
    sphero = SpheroService(log, factory=lambda name: made.append(FakeBolt(name)) or made[-1])
    study = Study(state, sphero, FakeTracker(), head, log, out_dir=tmp_path)
    client = TestClient(create_app(state, frames, log, sphero=sphero, out_dir=tmp_path, fps=200, study=study))
    client.corners = frames.rect_corners()
    client.sphero = frames.sphero_center()
    return client, state, study, sphero, made, tmp_path


def test_the_stick_drives_the_sphero(rig):
    client, _, _, sphero, made, _ = rig
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "command", "name": "sphero_connect", "toy": "SB-69F1"})
        wait_for(ws, lambda m: is_state(m) and m["state"]["sphero"]["status"] == "connected")
        ws.send_json({"type": "command", "name": "drive", "x": 1, "y": 0})
        ws.send_json({"type": "command", "name": "trial_end"})     # anything after it: the drive was handled
        wait_for(ws, is_state)
    sphero.wait_idle()
    assert ("drive", 90, config.DRIVE_MAX_SPEED) in made[0].calls


def test_trial_over_the_websocket_and_a_warning_reaches_the_page(rig):
    client, state, study, _, _, tmp = rig
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["state"]["study"]["running"] is False
        calibrate(ws, client)
        wait_for(ws, lambda m: is_state(m) and m["state"]["maze"])
        state.maze = open_maze(state.layout.cols, state.layout.rows)
        ws.send_json({"type": "command", "name": "trial_start", "participant": "P07", "condition": "haptic"})
        msg = wait_for(ws, lambda m: is_state(m) and m["state"]["study"]["running"])
        assert msg["state"]["study"]["participant"] == "P07"

        x0, y0 = state.layout.origin
        study.tracker.mm = (x0 + state.layout.cell_mm / 2, y0 + 80)
        study.drive(0, 1)
        study.tick()                                    # the study loop's thread, in the real program
        signal = wait_for(ws, lambda m: m["type"] == "signal")
        assert signal["kind"] == "haptic"
        ws.send_json({"type": "command", "name": "signal_result", "id": signal["id"], "kind": "haptic", "ok": False,
                      "note": "no controller"})
        assert wait_for(ws, lambda m: "didn't play" in str(m.get("text", "")))
    assert (tmp / "logs" / "P07.csv").exists()


def test_aiming_the_sphero_is_refused_during_a_trial(rig):
    client, state, _, sphero, made, _ = rig
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "command", "name": "sphero_connect", "toy": "SB-69F1"})
        wait_for(ws, lambda m: is_state(m) and m["state"]["sphero"]["status"] == "connected")
        calibrate(ws, client)
        wait_for(ws, lambda m: is_state(m) and m["state"]["maze"])
        state.maze = open_maze(state.layout.cols, state.layout.rows)
        ws.send_json({"type": "command", "name": "trial_start", "participant": "P08", "condition": "baseline"})
        wait_for(ws, lambda m: is_state(m) and m["state"]["study"]["running"])
        ws.send_json({"type": "command", "name": "sphero_aim"})
        assert wait_for(ws, lambda m: "before a trial" in str(m.get("text", "")))
    sphero.wait_idle()
    assert not [c for c in made[0].calls if c[0] == "roll"]
