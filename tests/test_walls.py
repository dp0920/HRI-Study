from webui import walls
from webui.maze import Box, Maze

# two cells side by side with a wall between them; the entrance is above the left cell
MAZE = Maze(2, 1, h=[[False, True], [True, False]], v=[[True, True, True]])
BOX = Box(0, 0, 100)
RIGHT = (1, 0)   # normal of the wall between the two cells, seen from the left cell


def test_it_can_only_change_cells_through_an_open_side():
    assert walls.next_cell(MAZE, BOX, (0, 0), 150, 50) == (0, 0)     # through the middle wall: stays
    assert walls.next_cell(MAZE, BOX, (0, 0), 50, 150) == (0, 0)     # through the bottom wall: stays
    assert walls.next_cell(MAZE, BOX, (0, 0), 50, -10) == (-1, 0)    # out of the entrance


def test_a_jump_is_a_tracking_glitch_and_losing_it_resets_the_cell():
    assert walls.next_cell(MAZE, BOX, (0, 0), 50, 350) == (0, 0)     # three cells away at once: ignored
    assert walls.next_cell(MAZE, BOX, None, 150, 50) == (0, 1)       # no cell yet: wherever it is seen


def test_it_stops_sooner_when_moving_toward_a_wall():
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 50, 50, (0, 0)) == []
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 90, 50, (0, 0)) == [(RIGHT, 10)]
    assert walls.walls_ahead(MAZE, BOX, (0, 0), 50, 50, (300, 0)) == [(RIGHT, 50)]


def test_a_wall_still_counts_after_the_sphero_rolls_over_it():
    assert (RIGHT, -5) in walls.walls_ahead(MAZE, BOX, (0, 0), 105, 50, (0, 0))


def test_block():
    near = [(RIGHT, 10)]
    assert walls.block(90, 30, near, (0, 0)) == (None, 0, 1.0)          # straight at it: stop
    assert walls.block(45, 30, near, (0, 0))[:2] == (0, 30)              # at an angle: slide along it
    assert walls.block(270, 30, near, (0, 0)) == (270, 30, 0.0)          # away: no change
    assert walls.block(0, 30, near, (100, 0))[:2] == (None, 0)           # seen rolling into it: stop
    assert walls.block(270, 30, near, (100, 0))[:2] == (270, 30)         # but it can still back away


def test_over_the_line_it_can_only_go_back():
    crossed = [(RIGHT, -5)]
    assert walls.block(0, 30, crossed, (0, 0))[:2] == (None, 0)          # along the wall: stop
    assert walls.block(270, 30, crossed, (0, 0))[:2] == (270, 30)        # back the way it came: allowed
