import pytest

from webui import config
from webui.backends import FakeHeadDriver
from webui.log import LogBus
from webui.state import AppState

FRAME = (1920, 1080)


def make(head=True, **kw):
    s = AppState(FRAME, FakeHeadDriver() if head else None, LogBus(), pitch=26, **kw)
    s.start()
    return s


@pytest.fixture
def app():
    return make()


def lines(app):
    return [r["text"] for r in app.log.history]


def test_starts_with_the_maze_on_screen(app):
    assert app.head.calls == [26]
    assert app.prompt.startswith("Tilt the head")
    assert app.to_dict()["maze"]["segments"]


def test_hand_aimed_camera_has_no_head():
    s = make(head=False)
    assert s.prompt.startswith("Point the camera") and not s.to_dict()["has_head"]
    s.handle_command("tilt_down")
    assert "no head to tilt" in lines(s)[-1]


def test_the_maze_is_a_flat_centered_square_with_equal_passages(app):
    box, maze = app.box, app.maze
    side = config.MAZE_FRAC * FRAME[1]
    assert box.cell == pytest.approx(side / maze.cols)
    assert box.x0 == pytest.approx((FRAME[0] - side) / 2) and box.y0 == pytest.approx((FRAME[1] - side) / 2)
    segs = app.segments
    assert len({s[4] for s in segs}) == 1                                   # every wall is equally thick
    lengths = {round(abs(x2 - x1) + abs(y2 - y1), 1) for x1, y1, x2, y2, _ in segs}
    assert lengths == {round(box.cell, 1)}                                   # every wall is one cell long
    assert all(x1 == x2 or y1 == y2 for x1, y1, x2, y2, _ in segs)           # nothing slanted


def test_selecting_a_maze_redraws_it(app):
    first = app.segments
    app.handle_command("maze", {"id": 2})
    assert app.maze_id == 2 and app.segments != first
    app.handle_command("maze", {"id": 99})
    assert app.maze_id == 2 and "no maze 99" in lines(app)[-1]


def test_pitch_limit(app):
    for _ in range(30):
        app.handle_command("tilt_down")
    assert app.pitch == 35 and "pitch limit" in lines(app)[-1]


def test_unknown_command(app):
    with pytest.raises(ValueError):
        app.handle_command("fly")
