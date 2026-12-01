import pytest

from webui import config                         # puts src/reachy on the import path
from floor import MazeLayout                     # src/reachy/floor.py
from webui.cbf import WallBarrier, runs, wall_segments_mm
from webui.maze import Maze

# The 3x3 maze from tests/js/overlay.test.mjs, 200 mm cells, near-left corner at the origin.
# The middle cell (row 1, col 1) has walls on its far side (y = 400) and near side (y = 200).
T, F = True, False
MAZE = Maze(3, 3, h=[[F, T, T], [T, T, F], [F, T, T], [T, T, F]],
            v=[[T, F, F, T], [T, F, F, T], [T, F, F, T]])
LAYOUT = MazeLayout(3, 3, 200.0, (0.0, 0.0))
MIDDLE = (300.0, 300.0)


@pytest.fixture
def barrier():
    return WallBarrier.for_maze(MAZE, LAYOUT, alpha=2.0, margin_mm=10)


def test_runs():
    assert runs([False, True, True, False, True]) == [(1, 3), (4, 5)]
    assert runs([False, False]) == []


def test_one_floor_segment_per_straight_run_of_wall():
    segs = wall_segments_mm(MAZE, LAYOUT).tolist()
    assert len(segs) == 6                                 # 4 horizontal runs + the 2 side borders
    assert [[200, 600], [600, 600]] in segs               # far border, after the entrance gap
    assert [[0, 0], [400, 0]] in segs                     # near border, before the exit gap
    assert [[0, 600], [0, 0]] in segs                     # left border, one segment


def test_clearance(barrier):
    r_safe = config.SPHERO_MM / 2 + config.WALL_FRAC * 200 / 2 + 10
    h, _ = barrier.check(MIDDLE, (0, 0))
    assert h == pytest.approx(100 - r_safe)                # 100 mm from both walls of the cell


def test_driving_along_the_corridor_is_safe(barrier):
    assert barrier.check(MIDDLE, (300, 0))[1] is False


def test_driving_at_a_close_wall_is_a_predicted_hit(barrier):
    assert barrier.check(MIDDLE, (0, 300))[1] is True     # toward the far wall
    assert barrier.check(MIDDLE, (0, 50))[1] is False     # slowly: fine (needs > alpha * h = ~95 mm/s)


def test_backing_away_from_a_wall_is_safe(barrier):
    assert barrier.check((300, 350), (0, -100))[1] is False


def test_a_far_wall_straight_ahead_warns_only_when_close_in_time(barrier):
    # the right border at x = 600 is 300 mm away: about 0.6 s at 500 mm/s, 1 s at 300 mm/s
    assert barrier.check(MIDDLE, (500, 0))[1] is True
    assert barrier.check(MIDDLE, (300, 0))[1] is False


def test_touching_a_drawn_wall_is_a_bump(barrier):
    assert barrier.touching((300, 360)) is True           # 40 mm from the far wall
    assert barrier.touching(MIDDLE) is False
