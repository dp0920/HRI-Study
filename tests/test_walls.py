import pytest

from webui import walls
from webui.maze import Box, Maze

# two cells side by side with a wall between them; the entrance is above the left cell
MAZE = Maze(2, 1, h=[[False, True], [True, False]], v=[[True, True, True]])
BOX = Box(0, 0, 100)


def test_it_can_only_change_cells_through_an_open_side():
    assert walls.next_cell(MAZE, (0, 0), (0, 1)) == (0, 0)      # through the middle wall: stays
    assert walls.next_cell(MAZE, (0, 0), (1, 0)) == (0, 0)      # through the bottom wall: stays
    assert walls.next_cell(MAZE, (0, 0), (-1, 0)) == (-1, 0)    # out of the entrance


def test_it_stops_sooner_when_moving_toward_a_wall():
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 50, 50, (0, 0)) == []
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 90, 50, (0, 0)) == [(1, 0)]
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 50, 50, (300, 0)) == [(1, 0)]


def test_a_wall_still_counts_after_the_sphero_rolls_over_it():
    assert (1, 0) in walls.walls_ahead(MAZE, BOX, (0, 0), 105, 50, (0, 0))


def test_block():
    right = [(1, 0)]
    assert walls.block(90, 30, right, (0, 0)) == (None, 0, 1.0)          # straight at it: stop
    assert walls.block(45, 30, right, (0, 0))[:2] == (0, 30)              # at an angle: slide along it
    assert walls.block(270, 30, right, (0, 0)) == (270, 30, 0.0)          # away: no change
    assert walls.block(0, 30, right, (100, 0))[:2] == (None, 0)           # seen rolling into it: stop
    assert walls.block(270, 30, right, (100, 0))[:2] == (270, 30)         # but it can still back away
