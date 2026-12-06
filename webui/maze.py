from dataclasses import dataclass


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


@dataclass
class Maze:
    """Walls of a cols x rows grid; row 0 is the far side."""
    cols: int
    rows: int
    h: list
    v: list
    entrance_col: int = 0              # gap in the far wall
    exit_col: int = -1                 # gap in the near wall; -1 means the last column
    maze_id: int = 0

    def __post_init__(self):
        if self.exit_col < 0:
            self.exit_col = self.cols - 1

    def to_dict(self):
        return {"cols": self.cols, "rows": self.rows, "walls": {"h": self.h, "v": self.v}, "id": self.maze_id}


@dataclass
class Box:
    """Where the maze is drawn: its top-left corner and cell size, in frame pixels."""
    x0: float
    y0: float
    cell: float


def load_bank():
    """The study's fixed mazes from maze_bank_data.py."""
    from .maze_bank_data import BANK
    walls = lambda rows: [[ch == "1" for ch in row] for row in rows]
    return [Maze(d["cols"], d["rows"], walls(d["h"]), walls(d["v"]), d["entrance_col"], d["exit_col"], d["id"])
            for d in BANK]
