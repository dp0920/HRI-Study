"""The study's fixed mazes (maze_bank_data.py): every participant gets exactly the same ones.
The generator and difficulty metrics that made them are in this file at commit a8ae40b."""
from dataclasses import dataclass

from . import config
from .maze import Maze


@dataclass(frozen=True)
class BankMaze:
    id: int
    cols: int
    rows: int
    k: float                 # cell width the maze was generated for, in Sphero diameters (cell_mm uses the config's)
    entrance_col: int
    exit_col: int
    h: tuple                 # rows + 1 strings of "1" (wall) / "0" (open), cols characters each
    v: tuple                 # rows strings, cols + 1 characters each
    metrics: dict

    @property
    def cell_mm(self):
        """The walls are fixed; their scale is config.STUDY_CELL_IN_SPHEROS, so the passages can be widened."""
        return config.STUDY_CELL_IN_SPHEROS * config.SPHERO_MM

    def maze(self):
        walls = lambda rows: [[ch == "1" for ch in row] for row in rows]
        return Maze(self.cols, self.rows, walls(self.h), walls(self.v), self.entrance_col, self.exit_col,
                    maze_id=self.id)


def load_bank():
    from .maze_bank_data import BANK
    return [BankMaze(d["id"], d["cols"], d["rows"], d["k"], d["entrance_col"], d["exit_col"],
                     tuple(d["h"]), tuple(d["v"]), d["metrics"]) for d in BANK]
