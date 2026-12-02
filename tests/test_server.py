import cv2
import pytest
from fastapi.testclient import TestClient

from webui.backends import make_fake_backends
from webui.log import LogBus
from webui.server import create_app
from webui.sphero import SpheroService
from webui.state import AppState

from test_sphero import FakeBolt


@pytest.fixture
def setup(tmp_path):
    frames, head = make_fake_backends(1920, 1080)
    log = LogBus()
    state = AppState(frames.size(), head, log)
    state.start()
    sphero = SpheroService(log, factory=FakeBolt)
    app = create_app(state, frames, log, sphero=sphero, out_dir=tmp_path, fps=200)
    client = TestClient(app)
    client.corners = frames.rect_corners()
    client.sphero = frames.sphero_center()
    return client, state, tmp_path


def calibrate(ws, client):
    ws.send_json({"type": "command", "name": "next"})
    for x, y in client.corners:                     # the four corners
        ws.send_json({"type": "click", "x": x, "y": y})


def wait_for(ws, check):
    for _ in range(50):
        msg = ws.receive_json()
        if check(msg):
            return msg
    raise AssertionError("message never arrived")


def is_state(msg):
    return msg["type"] == "state"


def test_index(setup):
    client, _, _ = setup
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "app.js" in r.text
    assert client.get("/static/app.js").status_code == 200
    assert r.headers["cache-control"] == "no-cache"
    assert client.get("/static/overlay.js").headers["cache-control"] == "no-cache"


def test_ws(setup):
    client, state, _ = setup
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()  # state first, then recent log lines
        assert is_state(first) and first["state"]["phase"] == "AIM"
        assert first["state"]["sphero"]["status"] == "disconnected"
        assert ws.receive_json()["text"] == "pitch = 26"

        calibrate(ws, client)
        msg = wait_for(ws, lambda m: is_state(m) and m["state"]["phase"] == "CHECK")
        assert msg["state"]["maze"]["segments"]

        ws.send_json({"type": "command", "name": "tilt_down"})
        assert wait_for(ws, is_state)["state"]["pitch"] == 28
        assert state.head.get_pitch() == 28


def test_ws_bad_messages_are_logged_not_fatal(setup):
    client, _, _ = setup
    with client.websocket_connect("/ws") as ws:
        ws.send_text("not json")
        ws.send_json({"type": "command", "name": "fly"})
        ws.send_json({"type": "click", "x": "abc"})
        assert wait_for(ws, lambda m: m.get("level") == "error")
        ws.send_json({"type": "command", "name": "tilt_down"})
        assert wait_for(ws, lambda m: is_state(m) and m["state"]["pitch"] == 28)


def test_sphero_over_ws(setup):
    client, _, _ = setup
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "command", "name": "sphero_connect", "toy": "sb-69f1"})
        msg = wait_for(ws, lambda m: is_state(m) and m["state"]["sphero"]["status"] == "connected")
        assert msg["state"]["sphero"] == {"name": "SB-69F1", "status": "connected", "battery": 87, "aim_offset": 0}
        ws.send_json({"type": "command", "name": "sphero_test"})
        assert wait_for(ws, lambda m: str(m.get("text", "")).startswith("Test roll done"))


def test_mjpeg(setup):
    client, _, _ = setup
    r = client.get("/video.mjpg?limit=1")
    assert r.headers["content-type"].startswith("multipart/x-mixed-replace")
    header, jpeg = r.content.split(b"\r\n\r\n", 1)
    assert header.startswith(b"--frame")
    assert jpeg[:2] == b"\xff\xd8"


def test_screenshot_and_save_frame(setup):
    client, _, tmp = setup
    with client.websocket_connect("/ws") as ws:
        calibrate(ws, client)
        ws.send_json({"type": "command", "name": "screenshot"})
        ws.send_json({"type": "command", "name": "save_frame"})
        wait_for(ws, lambda m: m.get("text") == "saved snapshot.png")

    shot = cv2.imread(str(next((tmp / "screenshots").glob("maze_*.png"))))
    raw = cv2.imread(str(tmp / "snapshot.png"))
    assert shot.shape == raw.shape == (1080, 1920, 3)

    def green(img):
        return int(((img[:, :, 1] > 200) & (img[:, :, 0] < 80) & (img[:, :, 2] < 80)).sum())
    assert green(shot) > 100 and green(raw) == 0  # the maze is drawn on the screenshot only
