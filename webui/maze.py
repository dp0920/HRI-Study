import random
from dataclasses import dataclass

from . import config


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


@dataclass
class Maze:
    """Walls of a cols x rows grid. Row 0 is the far side of the floor (the top of the picture).
    h[r][c]: wall along grid line r above cell (r, c); there are rows + 1 lines.
    v[r][c]: wall along grid line c left of cell (r, c); there are cols + 1 lines.
    The entrance is a gap in the far wall of cell (0, entrance_col), the exit a gap in the near wall of
    cell (rows - 1, exit_col); the exit defaults to the last column (the near-right corner)."""
    cols: int
    rows: int
    h: list
    v: list
    entrance_col: int = 0
    exit_col: int = -1
    maze_id: int = 0                   # which maze of the study's bank this is; 0 for a random one

    def __post_init__(self):
        if self.exit_col < 0:
            self.exit_col = self.cols - 1

    def to_dict(self):
        return {"cols": self.cols, "rows": self.rows, "walls": {"h": self.h, "v": self.v}, "id": self.maze_id}


def generate_maze(cols, rows, rng=None, entrance_col=0):
    """A random perfect maze (every cell reachable, no loops), carved by a depth-first backtracker.
    The entrance is in the far row at entrance_col; the exit is in the near row at the mirrored column
    (so a far-left entrance gets the near-right exit). The study does not use this at run time: its
    mazes come from the fixed bank (maze_bank.py), which is built from many of these."""
    rng = rng or random.Random()
    h = [[True] * cols for _ in range(rows + 1)]
    v = [[True] * (cols + 1) for _ in range(rows)]
    visited = {(0, entrance_col)}
    stack = [(0, entrance_col)]
    while stack:
        r, c = stack[-1]
        options = [(nr, nc) for nr, nc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1))
                   if 0 <= nr < rows and 0 <= nc < cols and (nr, nc) not in visited]
        if not options:
            stack.pop()
            continue
        nr, nc = rng.choice(options)
        if nr != r:
            h[max(r, nr)][c] = False   # knock out the wall between the two rows
        else:
            v[r][max(c, nc)] = False   # knock out the wall between the two columns
        visited.add((nr, nc))
        stack.append((nr, nc))
    exit_col = cols - 1 - entrance_col
    h[0][entrance_col] = False
    h[rows][exit_col] = False
    return Maze(cols, rows, h, v, entrance_col, exit_col)
