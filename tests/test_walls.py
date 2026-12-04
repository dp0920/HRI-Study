import math

import numpy as np
import pytest

from webui import config                         # puts src/reachy on the import path
from floor import MazeLayout                     # src/reachy/floor.py
from webui.maze import Maze
from webui.walls import Walls, runs, wall_segments_mm

# A 3x3 maze, 200 mm cells, near-left corner at the origin. The middle cell (row 1, col 1) has walls on
# its far side (y = 400) and near side (y = 200), and is open left and right.
T, F = True, False
MAZE = Maze(3, 3, h=[[F, T, T], [T, T, F], [F, T, T], [T, T, F]],
            v=[[T, F, F, T], [T, F, F, T], [T, F, F, T]])
LAYOUT = MazeLayout(3, 3, 200.0, (0.0, 0.0))
MIDDLE = (300.0, 300.0)
UP, RIGHT, DOWN = 0, 90, 180                     # headings: away from the camera, right, toward it


@pytest.fixture
def walls():
    return Walls.for_maze(MAZE, LAYOUT, reaction_s=0.5, margin_mm=10)


def drive_seen(walls, path, dt=0.1):
    """The camera sees the Sphero at each point of path, dt apart."""
    for i, p in enumerate(path):
        walls.see(p, i * dt)


def test_runs():
    assert runs([False, True, True, False, True]) == [(1, 3), (4, 5)]
    assert runs([False, False]) == []


def test_one_floor_segment_per_straight_run_of_wall():
    segs = wall_segments_mm(MAZE, LAYOUT).tolist()
    assert len(segs) == 6
    assert [[200, 600], [600, 600]] in segs
    assert [[0, 600], [0, 0]] in segs


def test_unseen_or_stopped_commands_pass_through(walls):
    assert walls.command(UP, 30) == (UP, 30, False)          # not seen yet
    walls.see(MIDDLE, 0)
    assert walls.command(UP, 0) == (UP, 0, False)
    assert walls.command(None, 0) == (None, 0, False)


def test_along_a_corridor_nothing_changes(walls):
    walls.see(MIDDLE, 0)
    assert walls.command(RIGHT, 35) == (RIGHT, 35, False)


def test_straight_at_a_wall_it_slows_and_then_stops_before_it(walls):
    walls.see((300, 300), 0)                                  # 100 mm from the far wall
    heading, speed, limited = walls.command(UP, 35)
    assert limited and heading == UP and 0 < speed < 35       # slowed
    walls.see((300, 400 - walls.clearance), 1)                # at the stopping line
    walls.vel[:] = 0
    assert walls.command(UP, 35) == (UP, 0, True)             # stopped
    assert walls.command(DOWN, 20) == (DOWN, 20, False)       # back out: free


def test_at_an_angle_it_slides_along_the_wall(walls):
    walls.see((300, 400 - walls.clearance), 0)
    heading, speed, limited = walls.command(30, 35)           # 30 degrees right of straight at it
    assert limited and abs(heading - RIGHT) <= 2
    assert speed == max(config.SLIDE_MIN_SPEED, int(35 * math.sin(math.radians(30))))


def test_a_fast_sphero_is_slowed_earlier_than_a_slow_one(walls):
    slow, fast = Walls.for_maze(MAZE, LAYOUT, reaction_s=0.5, margin_mm=10), walls
    drive_seen(slow, [(300, 249), (300, 250)])                # creeping: 10 mm/s
    drive_seen(fast, [(300, 200), (300, 225), (300, 250)])    # 250 mm/s, toward the far wall
    assert slow.command(UP, 35)[1] > fast.command(UP, 35)[1]
    assert fast.command(UP, 35)[1] <= 1                       # it would be at the wall before it could stop


def test_it_can_never_be_pushed_through_a_wall_it_overshot(walls):
    drive_seen(walls, [(300, 300), (300, 330), (300, 360), (300, 390), (300, 410)])   # lag: centre past y = 400
    walls.vel[:] = 0
    assert walls.command(UP, 35) == (UP, 0, True)             # onward: no
    assert walls.command(DOWN, 20) == (DOWN, 20, False)       # back the way it came: yes
    assert walls.gap() < 0                                    # and it counts as touching


def test_round_the_end_of_a_wall_it_curves_instead_of_sticking():
    w = Walls(np.array([[[0.0, 0.0], [200.0, 0.0]]]), 200.0, reaction_s=0.5, margin_mm=10)
    w.see((215, 45), 0)                                       # just past the wall's right end, inside the margin
    assert w.command(225, 35)[1] > 0                          # down-left, round the end


def test_into_a_corner_it_stops():
    w = Walls(np.array([[[0.0, 0.0], [0.0, 400.0]], [[0.0, 400.0], [200.0, 400.0]]]), 200.0,
              reaction_s=0.5, margin_mm=10)
    w.see((w.clearance - 1, 400 - w.clearance + 1), 0)        # in the corner of a left and a far wall
    assert w.command(315, 35)[1] == 0                         # up-left, into the corner


def test_gap_is_the_distance_to_the_nearest_drawn_wall(walls):
    walls.see(MIDDLE, 0)
    assert walls.gap() == pytest.approx(100 - walls.contact)
    walls.forget()
    assert walls.gap() is None


def test_a_sphero_picked_up_and_put_down_elsewhere_is_not_trapped(walls):
    drive_seen(walls, [(300, 300), (300, 330), (300, 360), (300, 390), (300, 410)])   # overshot the far wall
    walls.see((300, 500), 0.6)                                # carried well past it, by hand: a jump
    walls.vel[:] = 0
    assert walls.gap() > 0                                    # where it is now is simply where it is
    assert walls.command(RIGHT, 20) == (RIGHT, 20, False)     # free to drive along the corridor it's in


def test_found_again_after_the_camera_lost_it_starts_afresh(walls):
    drive_seen(walls, [(300, 300), (300, 330), (300, 360), (300, 390), (300, 410)])
    walls.forget()                                            # the camera lost it
    walls.see((300, 450), 2.0)
    assert walls.gap() > 0


def test_sliding_round_the_end_of_a_wall_is_fast_enough_to_actually_move():
    # an opening to the left whose edge is a wall end; the Sphero is a little off-centre, so pushing left
    # would clip the end: it must slide round it at a speed the Sphero really moves at, not crawl
    w = Walls(np.array([[[0.0, 0.0], [0.0, -300.0]]]), 255.5, reaction_s=0.7, margin_mm=15)   # end at (0, 0)
    w.see((100, 38), 0)                                       # 38 mm past the end: pushing left would clip it
    heading, speed, limited = w.command(270, 35)
    assert limited and speed >= config.SLIDE_MIN_SPEED
    assert 270 < heading < 360                                # up-left: round the end, not into it


def test_straight_at_a_wall_still_stops_instead_of_sliding(walls):
    walls.see((300, 400 - walls.clearance), 0)
    assert walls.command(3, 35)[1] == 0                       # 3 degrees off straight at it


@pytest.mark.parametrize("start", [(100, 60), (100, 35), (80, 45)])
def test_from_a_standstill_next_to_a_wall_end_it_slides_round_it_fast_enough_to_move(start):
    # a corridor running left under a ceiling, with a wall coming up from below that ends at (0, 0);
    # the Sphero stands just right of that end, a little low, and the stick pushes left
    cell = 255.5
    w = Walls(np.array([[[-1000, cell], [1000, cell]], [[-1000, 0], [-cell, 0]], [[0, 0], [0, -800]]], float), cell,
              reaction_s=0.7, margin_mm=15)
    w.see(start, 0)
    heading, speed, limited = w.command(270, 35)
    assert limited and speed >= config.SLIDE_MIN_SPEED and 270 < heading < 360   # up-left round the end
