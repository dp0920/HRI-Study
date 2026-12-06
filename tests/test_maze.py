from webui.maze import load_bank


def reachable(m, start):
    """Every cell you can walk to from start (row, col)."""
    seen, todo = {start}, [start]
    while todo:
        r, c = todo.pop()
        for nr, nc, wall in [(r - 1, c, m.h[r][c]), (r + 1, c, m.h[r + 1][c]), (r, c - 1, m.v[r][c]), (r, c + 1, m.v[r][c + 1])]:
            if 0 <= nr < m.rows and 0 <= nc < m.cols and not wall and (nr, nc) not in seen:
                seen.add((nr, nc))
                todo.append((nr, nc))
    return seen


def test_every_maze_has_one_entrance_one_exit_and_no_dead_cells():
    for m in load_bank():
        assert [c for c, wall in enumerate(m.h[0]) if not wall] == [m.entrance_col]
        assert [c for c, wall in enumerate(m.h[-1]) if not wall] == [m.exit_col]
        assert len(reachable(m, (0, m.entrance_col))) == m.cols * m.rows
