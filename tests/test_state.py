import pytest

from webui import config
from webui.backends import FakeFrameSource, FakeHeadDriver
from webui.log import LogBus
from webui.state import AppState

FRAME = (1920, 1080)
CORNERS = FakeFrameSource(*FRAME).rect_corners()   # the fake floor rectangle, in click order
SPHERO = FakeFrameSource(*FRAME).sphero_center()   # the fake sphero's centre


def make(head=True, **kw):
    s = AppState(FRAME, FakeHeadDriver() if head else None, LogBus(), pitch=26, **kw)
    s.start()
    return s


@pytest.fixture
def app():
    return make()


def to_corners(app):
    app.handle_command("next")


def click_corners(app):
    to_corners(app)
    for x, y in CORNERS:
        app.handle_click(x, y)


def calibrate(app):
    """Set up the floor: the four corners, after which the maze is drawn."""
    click_corners(app)


def lines(app):
    return [r["text"] for r in app.log.history]


def test_starts_on_aim_with_head(app):
    assert app.head.calls == [26]
    assert app.phase == "AIM" and app.to_dict()["step"] == 1
    assert app.prompt.startswith("Tilt the head")


def test_hand_aimed_camera_has_no_head():
    s = make(head=False)
    assert s.prompt.startswith("Point the camera") and not s.to_dict()["has_head"]
    s.handle_command("tilt_down")
    assert s.pitch == 26 and "no head to tilt" in lines(s)[-1]


def test_the_reference_is_always_the_123_mm_marker(app):
    assert config.MARKER_MM == 123 and app.rect_mm == (123, 123)
    assert app.to_dict()["marker_mm"] == 123
    app.handle_command("next")
    assert app.phase == "CORNERS" and app.to_dict()["step"] == 2
    assert "Detect marker" in app.prompt
    app.handle_click(*CORNERS[0])
    assert app.prompt == "Click the NEAR-RIGHT corner of the 123 mm marker (2 of 4)"


def test_corner_prompts_and_undo(app):
    to_corners(app)
    app.handle_click(*CORNERS[0])
    assert "NEAR-RIGHT" in app.prompt and "(2 of 4)" in app.prompt
    app.handle_command("undo")
    assert app.clicks == [] and "near-left" in app.prompt


def test_four_corners_draw_the_fixed_maze_in_perspective(app):
    click_corners(app)
    d = app.to_dict()
    assert d["phase"] == "CHECK" and d["step"] == 3 and d["clicks"] == []
    m = d["maze"]
    bank = app.current_maze()
    assert (m["cols"], m["rows"], m["id"]) == (bank.cols, bank.rows, bank.id)
    assert m["cell_mm"] == bank.cell_mm == config.STUDY_CELL_IN_SPHEROS * config.SPHERO_MM
    assert m["walls"] == {"h": bank.maze().h, "v": bank.maze().v}          # exactly the bank's walls
    assert "Maze 1" in app.prompt and "put the Sphero on the entrance" in app.prompt
    # walls are in frame pixels, on screen, near walls drawn thicker than far ones
    assert all(0 <= x <= FRAME[0] and 0 <= y <= FRAME[1]
               for x1, y1, x2, y2, _ in m["segments"] for x, y in ((x1, y1), (x2, y2)))
    near = max(m["segments"], key=lambda s: s[1])
    far = min(m["segments"], key=lambda s: s[1])
    assert near[4] > far[4]


def test_the_maze_lies_just_beyond_the_reference(app):
    click_corners(app)
    lay = app.layout
    cx, cy = app.floor.ref_center_mm
    x0, y0 = lay.origin
    assert x0 + lay.cols * lay.cell_mm / 2 == pytest.approx(cx)               # centred on it
    assert y0 == pytest.approx(cy + app.rect_mm[1] / 2 + config.MAZE_GAP_MM)  # beyond its far edge


def test_the_same_maze_every_time(app):
    """What a participant drives through does not depend on how this session was calibrated."""
    click_corners(app)
    first = (app.maze.to_dict(), app.layout.cols, app.layout.rows, app.layout.cell_mm, app.layout.entrance_col)
    other = make()
    to_corners(other)
    for x, y in CORNERS:
        other.handle_click(x + 1.5, y - 1.0)          # clicked a little differently
    second = (other.maze.to_dict(), other.layout.cols, other.layout.rows, other.layout.cell_mm,
              other.layout.entrance_col)
    assert first == second


def test_corners_in_the_wrong_order_are_rejected(app):
    to_corners(app)
    for x, y in [CORNERS[0], CORNERS[2], CORNERS[1], CORNERS[3]]:
        app.handle_click(x, y)
    assert app.phase == "CORNERS" and app.clicks == [] and app.floor is None
    assert "don't make a square" in app.prompt


def test_maze_selection_and_cycling(app):
    ids = app.to_dict()["bank"]["ids"]
    assert ids == [item.id for item in app.bank] and len(ids) >= 3
    calibrate(app)
    seen = [app.maze.maze_id]
    for _ in range(len(ids)):
        app.handle_command("new_maze")                # the next maze of the bank, round and round
        seen.append(app.maze.maze_id)
    assert seen == ids + [ids[0]] if seen[0] == ids[0] else True
    assert sorted(set(seen)) == sorted(ids)
    app.handle_command("maze", {"id": ids[2]})
    assert app.maze_id == ids[2] and app.maze.maze_id == ids[2] and app.phase == "CHECK"
    assert app.to_dict()["maze"]["walls"]["h"] == app.current_maze().maze().h


def test_an_unknown_maze_is_refused(app):
    calibrate(app)
    before = app.maze_id
    for bad in (0, 99, "x", None):
        app.handle_command("maze", {"id": bad})
        assert app.maze_id == before
    assert "There is no maze" in lines(app)[-1]


def test_a_maze_can_be_chosen_before_calibrating(app):
    app.handle_command("maze", {"id": 3})
    assert app.maze_id == 3 and app.maze is None
    calibrate(app)
    assert app.maze.maze_id == 3


def test_no_fit_says_so_and_a_click_is_not_a_floor_end(app):
    calibrate(app)
    app.floor.place_maze = lambda *args, **kw: None
    app.build_maze()
    assert app.maze is None and "doesn't fit in view" in app.prompt
    assert not app.handle_click(960, 450) and app.floor_end_y is None


def test_tilting_after_calibration_asks_for_corners_again(app):
    calibrate(app)
    app.handle_command("tilt_down")
    assert app.pitch == 28 and app.head.calls[-1] == 28
    assert app.phase == "CORNERS" and app.maze is None


def test_pitch_limit(app):
    for _ in range(30):
        app.handle_command("tilt_down")
    assert app.pitch == 35 and "pitch limit" in lines(app)[-1]


def test_floor_end_keeps_the_maze_off_a_wall(app):
    calibrate(app)
    app.handle_command("accept")
    assert app.phase == "DONE" and app.prompt.startswith("Ready:")
    app.handle_click(960, 20)                      # above the horizon: not floor
    assert "isn't floor" in app.prompt and app.floor_end_y is None
    app.handle_click(960, 150)                     # beyond the maze's far side: it still fits
    assert app.floor_end_y is not None and app.maze is not None
    app.handle_click(960, 700)                     # the floor ends nearer than the maze's far side: no maze
    assert app.maze is None and app.phase == "CHECK"
    app.handle_command("clear_floor_end")
    assert app.floor_end_y is None and app.maze is not None


def test_back_and_start_over(app):
    calibrate(app)
    app.handle_command("back")
    assert app.phase == "CORNERS" and app.floor is None and app.maze is None
    app.handle_command("back")
    assert app.phase == "AIM"
    app.handle_command("start_over")
    assert app.phase == "AIM"


def test_outside_clicks_ignored(app):
    to_corners(app)
    for x, y in [(-1, 10), (10, -1), (1920, 10), (10, 1080)]:
        assert not app.handle_click(x, y)
    assert app.clicks == []


def test_unknown_command(app):
    with pytest.raises(ValueError):
        app.handle_command("fly")

