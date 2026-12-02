"""The study's fixed mazes: every participant gets the same few mazes, exactly.

A bank maze freezes everything that decides what a participant drives through: its size, the cell
width (in Sphero diameters), the entrance and exit, and the walls themselves (not a seed, so a change
in Python's random numbers cannot alter them). The mazes are made once, offline:

    python -m webui.maze_bank                 # make the bank (webui/maze_bank_data.py), print its table
    python -m webui.maze_bank --show          # print the bank that is there: table and drawings

The table is the evidence for the methods section: the mazes are matched in difficulty (solution
length, turns, dead ends, decision points, longest straight), not just "hard". The mazes are chosen
from thousands of random ones as the closest to one medium-hard target, and no maze is a repeat of
another (or a copy of one that is turned round or driven backwards).
"""
import argparse
import pprint
import random
import statistics
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from . import config
from .maze import Maze, generate_maze

DATA_FILE = Path(__file__).with_name("maze_bank_data.py")
METRICS = ("path", "turns", "dead_ends", "decisions", "straight")
MAX_SHARED = 0.75            # two mazes may share at most this fraction of their passages


@dataclass(frozen=True)
class BankMaze:
    id: int
    cols: int
    rows: int
    k: float                 # cell width, in Sphero diameters
    entrance_col: int
    exit_col: int
    h: tuple                 # rows + 1 strings of "1" (wall) / "0" (open), cols characters each
    v: tuple                 # rows strings, cols + 1 characters each
    metrics: dict

    @property
    def cell_mm(self):
        return self.k * config.SPHERO_MM

    def maze(self):
        walls = lambda rows: [[ch == "1" for ch in row] for row in rows]
        return Maze(self.cols, self.rows, walls(self.h), walls(self.v), self.entrance_col, self.exit_col,
                    maze_id=self.id)

    def validate(self):
        """Raises ValueError unless this is a well-formed perfect maze with its entrance and exit where
        it says."""
        if len(self.h) != self.rows + 1 or any(len(r) != self.cols for r in self.h):
            raise ValueError(f"maze {self.id}: bad horizontal walls")
        if len(self.v) != self.rows or any(len(r) != self.cols + 1 for r in self.v):
            raise ValueError(f"maze {self.id}: bad vertical walls")
        m = self.maze()
        if [c for c, wall in enumerate(m.h[0]) if not wall] != [self.entrance_col]:
            raise ValueError(f"maze {self.id}: the far wall is not closed except at the entrance")
        if [c for c, wall in enumerate(m.h[-1]) if not wall] != [self.exit_col]:
            raise ValueError(f"maze {self.id}: the near wall is not closed except at the exit")
        if not all(row[0] and row[-1] for row in m.v):
            raise ValueError(f"maze {self.id}: the side walls are not closed")
        edges = passages(m)
        cells = self.cols * self.rows
        if len(edges) != cells - 1 or len(reachable(m, (0, self.entrance_col))) != cells:
            raise ValueError(f"maze {self.id}: not a perfect maze (every cell reachable, no loops)")


def load_bank():
    """The study's mazes (validated), or a clear error if the bank has not been made."""
    try:
        from .maze_bank_data import BANK
    except ImportError:
        raise RuntimeError("There is no maze bank yet: run  python -m webui.maze_bank") from None
    bank = [BankMaze(d["id"], d["cols"], d["rows"], d["k"], d["entrance_col"], d["exit_col"],
                     tuple(d["h"]), tuple(d["v"]), d["metrics"]) for d in BANK]
    for item in bank:
        item.validate()
    return bank


# ---- looking at a maze ----

def neighbours(maze, cell):
    """The cells you can walk to from `cell`, with the direction of each step ((dr, dc))."""
    r, c = cell
    steps = (((-1, 0), maze.h[r][c]), ((1, 0), maze.h[r + 1][c]), ((0, -1), maze.v[r][c]), ((0, 1), maze.v[r][c + 1]))
    return [((r + dr, c + dc), (dr, dc)) for (dr, dc), wall in steps
            if not wall and 0 <= r + dr < maze.rows and 0 <= c + dc < maze.cols]


def cells(maze):
    return [(r, c) for r in range(maze.rows) for c in range(maze.cols)]


def reachable(maze, start):
    seen, todo = {start}, [start]
    while todo:
        for nxt, _ in neighbours(maze, todo.pop()):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return seen


def passages(maze):
    """The open walls between cells, as a set of frozenset({cell, cell})."""
    return {frozenset((cell, nxt)) for cell in cells(maze) for nxt, _ in neighbours(maze, cell)}


def solution(maze):
    """The cells from the entrance to the exit (the one way through), as a list."""
    start, goal = (0, maze.entrance_col), (maze.rows - 1, maze.exit_col)
    parent, todo = {start: None}, deque([start])
    while todo:
        cell = todo.popleft()
        for nxt, _ in neighbours(maze, cell):
            if nxt not in parent:
                parent[nxt] = cell
                todo.append(nxt)
    path, cell = [], goal
    while cell is not None:
        path.append(cell)
        cell = parent[cell]
    return path[::-1]


def measure(maze):
    """How hard a maze is to drive: cells on the way through, turns on it, dead ends anywhere, decision
    points on it (cells where a wrong way is possible), and its longest straight run."""
    path = solution(maze)
    moves = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]
    heading, turns = (1, 0), 0                               # the entrance faces into the maze: toward the camera
    for move in moves + [(1, 0)]:                            # and the exit leads out the same way
        turns += move != heading
        heading = move
    gaps = {(0, maze.entrance_col), (maze.rows - 1, maze.exit_col)}
    dead_ends = sum(len(neighbours(maze, (r, c))) + ((r, c) in gaps) == 1
                    for r in range(maze.rows) for c in range(maze.cols))
    decisions = sum(len(neighbours(maze, cell)) >= 3 for cell in path)
    return {"path": len(path), "turns": turns, "dead_ends": dead_ends, "decisions": decisions,
            "straight": longest_straight(moves)}


def longest_straight(moves):
    """The most cells in a straight line along the route."""
    best = run = 1
    for a, b in zip(moves, moves[1:]):
        run = run + 1 if a == b else 1
        best = max(best, run)
    return best + 1 if moves else 1


def symmetries(maze):
    """The ways to turn or flip a maze that keep its entrance and exit where they are (or swapped, which
    is the same maze driven backwards): functions from a cell to a cell."""
    R, C = maze.rows, maze.cols
    ends = {(0, maze.entrance_col), (R - 1, maze.exit_col)}
    moves = [lambda r, c: (r, c), lambda r, c: (R - 1 - r, C - 1 - c),
             lambda r, c: (r, C - 1 - c), lambda r, c: (R - 1 - r, c)]
    if R == C:
        moves += [lambda r, c: (c, r), lambda r, c: (C - 1 - c, R - 1 - r),
                  lambda r, c: (c, R - 1 - r), lambda r, c: (C - 1 - c, r)]
    return [f for f in moves if {f(*cell) for cell in ends} == ends]


def shared_fraction(a, b):
    """Of a maze's passages, the largest share that another maze has too, over every symmetry."""
    edges_a, edges_b = passages(a), passages(b)
    best = 0
    for f in symmetries(a):
        turned = {frozenset(f(*cell) for cell in edge) for edge in edges_b}
        best = max(best, len(edges_a & turned))
    return best / len(edges_a)


def draw(maze):
    """The maze as text: + - | for walls, S the entrance, E the exit, . the way through."""
    path = set(solution(maze))
    out = []
    for r in range(maze.rows + 1):
        out.append("+" + "+".join("---" if maze.h[r][c] else "   " for c in range(maze.cols)) + "+")
        if r < maze.rows:
            cells = []
            for c in range(maze.cols):
                mark = "S" if (r, c) == (0, maze.entrance_col) else "E" if (r, c) == (maze.rows - 1, maze.exit_col) \
                    else "." if (r, c) in path else " "
                cells.append(f" {mark} ")
            out.append("".join(("|" if maze.v[r][c] else " ") + cells[c] for c in range(maze.cols))
                       + ("|" if maze.v[r][maze.cols] else " "))
    return "\n".join(out)


# ---- making the bank ----

def choose(cols, rows, n, seed, candidates, percentile, entrance_col=0):
    """The n mazes closest to one medium-hard target, no two alike. Returns (mazes, target, pool size)."""
    rng = random.Random(seed)
    pool = []
    for _ in range(candidates):
        maze = generate_maze(cols, rows, rng, entrance_col)
        pool.append((measure(maze), maze))
    # the sane ones: not a straight corridor to the exit, and with places to go wrong
    ok = [(m, maze) for m, maze in pool
          if m["straight"] <= max(3, min(cols, rows) - 1) and m["dead_ends"] >= 3 and m["decisions"] >= 2]
    if len(ok) < n:
        raise SystemExit(f"Only {len(ok)} candidates pass the checks: raise --candidates")
    lengths = sorted(m["path"] for m, _ in ok)
    path_target = lengths[min(len(lengths) - 1, int(percentile * len(lengths)))]
    near = [m for m, _ in ok if abs(m["path"] - path_target) <= 1]
    target = {key: statistics.median(m[key] for m in near) for key in METRICS}
    spread = {key: max(1.0, statistics.pstdev(m[key] for m, _ in ok)) for key in METRICS}
    ranked = sorted(ok, key=lambda item: sum(abs(item[0][key] - target[key]) / spread[key] for key in METRICS))
    chosen = []
    for m, maze in ranked:
        if all(shared_fraction(maze, other) <= MAX_SHARED for _, other in chosen):
            chosen.append((m, maze))
            if len(chosen) == n:
                break
    if len(chosen) < n:
        raise SystemExit(f"Only {len(chosen)} different mazes found near the target: raise --candidates")
    return chosen, target, len(ok)


def write_bank(chosen, k, meta, path=DATA_FILE):
    bank = []
    for number, (m, maze) in enumerate(chosen, 1):
        bank.append({"id": number, "cols": maze.cols, "rows": maze.rows, "k": k,
                     "entrance_col": maze.entrance_col, "exit_col": maze.exit_col,
                     "h": ["".join("1" if w else "0" for w in row) for row in maze.h],
                     "v": ["".join("1" if w else "0" for w in row) for row in maze.v],
                     "metrics": m})
    path.write_text('"""The study\'s fixed mazes. Generated by `python -m webui.maze_bank`: do not edit by hand.\n\n'
                    'Changing this file changes the experiment. Once trials have started, keep it as it is.\n"""\n'
                    f"META = {pprint.pformat(meta, width=100, sort_dicts=False)}\n\n"
                    f"BANK = {pprint.pformat(bank, width=100, sort_dicts=False)}\n")
    return bank


def table(bank):
    """The bank's metrics as text, with the cell size and the room the Sphero has in a cell."""
    first = bank[0]
    clearance = (first.cell_mm - config.SPHERO_MM) / 2
    lines = [f"{len(bank)} mazes, {first.cols} x {first.rows} cells, cell {first.cell_mm:.1f} mm "
             f"({first.k:g} Sphero diameters), {clearance:.1f} mm of clearance each side of the Sphero",
             "id  " + "  ".join(f"{key:>9}" for key in METRICS)]
    for item in bank:
        lines.append(f"{item.id:<3} " + "  ".join(f"{item.metrics[key]:>9}" for key in METRICS))
    for label, fn in (("mean", statistics.mean), ("sd", statistics.pstdev)):
        lines.append(f"{label:<3} " + "  ".join(f"{fn(item.metrics[key] for item in bank):>9.2f}" for key in METRICS))
    worst = max(shared_fraction(a.maze(), b.maze()) for i, a in enumerate(bank) for b in bank[i + 1:]) if len(bank) > 1 else 0
    lines.append(f"most passages any two mazes share (over every turn and flip): {worst:.0%}")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--cols", type=int, default=6)
    p.add_argument("--rows", type=int, default=6)
    p.add_argument("--k", type=float, default=config.STUDY_CELL_IN_SPHEROS, help="cell width in Sphero diameters")
    p.add_argument("-n", type=int, default=len(config.CONDITIONS), help="how many mazes: one per condition")
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--candidates", type=int, default=20000)
    p.add_argument("--percentile", type=float, default=0.7,
                   help="difficulty: the target solution length is this share of the way up the candidates (0.7 = medium-hard)")
    p.add_argument("--show", action="store_true", help="only print the bank that exists")
    args = p.parse_args()
    if not args.show:
        if DATA_FILE.exists():
            answer = input(f"{DATA_FILE.name} already exists. Making a new bank replaces the study's mazes. Type 'replace': ")
            if answer.strip() != "replace":
                raise SystemExit("Kept the existing bank.")
        chosen, target, passing = choose(args.cols, args.rows, args.n, args.seed, args.candidates, args.percentile)
        meta = {"cols": args.cols, "rows": args.rows, "k": args.k, "n": args.n, "seed": args.seed,
                "candidates": args.candidates, "passing_the_checks": passing, "percentile": args.percentile,
                "target": target}
        write_bank(chosen, args.k, meta)
        print(f"wrote {DATA_FILE}  (target {target})")
    bank = load_bank()
    print(table(bank))
    for item in bank:
        print(f"\nMaze {item.id}   " + "  ".join(f"{key} {item.metrics[key]}" for key in METRICS))
        print(draw(item.maze()))


if __name__ == "__main__":
    main()
