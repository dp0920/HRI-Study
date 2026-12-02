import random

import pytest

from webui.maze import generate_maze


def maze(cols=10, rows=6, seed=0):
    return generate_maze(cols, rows, random.Random(seed))


def reachable(m, start):
    """Every cell you can walk to from start (row, col)."""
    seen, todo = {start}, [start]
    while todo:
        r, c = todo.pop()
        steps = [(r - 1, c, m.h[r][c]), (r + 1, c, m.h[r + 1][c]), (r, c - 1, m.v[r][c]), (r, c + 1, m.v[r][c + 1])]
        for nr, nc, wall in steps:
            if 0 <= nr < m.rows and 0 <= nc < m.cols and not wall and (nr, nc) not in seen:
                seen.add((nr, nc))
                todo.append((nr, nc))
    return seen


@pytest.mark.parametrize("seed", range(5))
@pytest.mark.parametrize("cols, rows", [(10, 6), (18, 10), (3, 3), (30, 30)])
def test_maze_is_perfect(seed, cols, rows):
    m = maze(cols, rows, seed)
    assert len(reachable(m, (0, 0))) == m.cols * m.rows           # every cell reachable
    # exactly cols*rows - 1 open internal walls (a tree: no loops)
    open_h = sum(not w for row in m.h[1:-1] for w in row)
    open_v = sum(not w for row in m.v for w in row[1:-1])
    assert open_h + open_v == m.cols * m.rows - 1


def test_wall_shape_borders_entrance_and_exit():
    m = maze()
    h, v = m.to_dict()["walls"]["h"], m.to_dict()["walls"]["v"]
    assert len(h) == m.rows + 1 and all(len(row) == m.cols for row in h)
    assert len(v) == m.rows and all(len(row) == m.cols + 1 for row in v)
    assert h[0] == [False] + [True] * (m.cols - 1)       # entrance: far-left
    assert h[-1] == [True] * (m.cols - 1) + [False]      # exit: near-right
    assert all(row[0] and row[-1] for row in v)


@pytest.mark.parametrize("entrance", [0, 3, 9])
def test_the_entrance_can_be_anywhere_in_the_far_row_with_the_exit_mirrored(entrance):
    m = generate_maze(10, 6, random.Random(1), entrance_col=entrance)
    assert (m.entrance_col, m.exit_col) == (entrance, 9 - entrance)
    assert [c for c, wall in enumerate(m.h[0]) if not wall] == [entrance]
    assert [c for c, wall in enumerate(m.h[-1]) if not wall] == [9 - entrance]
    assert len(reachable(m, (0, entrance))) == 60 and (5, 9 - entrance) in reachable(m, (0, entrance))


def test_seeds():
    assert maze(seed=42).to_dict() == maze(seed=42).to_dict()
    assert len({str(maze(18, 10, i).h) for i in range(10)}) >= 9
