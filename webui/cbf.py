"""Control barrier function on the maze walls: predicts wall hits (the study warns) and limits the
Sphero's speed near them.

Positions are floor millimetres (x right, y away from the camera), as in src/reachy/floor.py.
For each wall segment i, with p the Sphero's centre:

    h_i(p) = distance(p, wall i) - r_safe        (h_i >= 0: clear of that wall)
    r_safe = Sphero radius + half the drawn wall thickness + a margin

A stick command v (the floor velocity it asks for) is safe if, for every wall,

    dh_i/dt = n_i . v >= -alpha * h_i            (n_i: unit vector from the wall to p)

In words: the Sphero may approach a wall, but slower the closer it is, so that it would take at
least about 1/alpha seconds to reach it. A command that breaks this for any wall is a predicted
wall hit: the study warns, and `limit` slows the Sphero to HIT_SPEED_FACTOR of the stick's speed.

Once the Sphero is already inside a wall's margin (h_i < 0, e.g. nudged in, or the camera put it
there), the rule is only that it must not go further in (n_i . v >= 0). Asking it to leave at a
minimum speed would trap it: sliding out along the wall, or in a corner, would count as a hit and
be slowed for good.
"""
import math

import numpy as np

from . import config
from .drive import floor_velocity, heading_vector


def runs(walls):
    """[(start, end)] of each run of consecutive True: [F, T, T, F, T] -> [(1, 3), (4, 5)]."""
    out, start = [], None
    for i, wall in enumerate(list(walls) + [False]):
        if wall and start is None:
            start = i
        elif not wall and start is not None:
            out.append((start, i))
            start = None
    return out


def wall_segments_mm(maze, layout):
    """The maze walls as floor segments, array (N, 2, 2) in mm. Same grid-to-floor mapping as
    AppState.wall_segments (row 0 is the far side), but each straight run of wall is ONE segment:
    the joint between two cell-sized pieces would otherwise look like a corner to the barrier."""
    cell = layout.cell_mm
    x0, y0 = layout.origin
    depth = maze.rows * cell

    def ground(c, r):
        return (x0 + c * cell, y0 + depth - r * cell)

    ends = [(ground(a, r), ground(b, r)) for r, line in enumerate(maze.h) for a, b in runs(line)]
    ends += [(ground(c, a), ground(c, b)) for c in range(maze.cols + 1)
             for a, b in runs(row[c] for row in maze.v)]
    return np.array(ends, np.float64).reshape(-1, 2, 2)


class WallBarrier:
    def __init__(self, segments, cell_mm, alpha=config.CBF_ALPHA, margin_mm=config.CBF_MARGIN_MM):
        self.a, self.b = segments[:, 0], segments[:, 1]
        self.alpha = alpha
        self.r_contact = config.SPHERO_MM / 2 + config.WALL_FRAC * cell_mm / 2   # touching the drawn wall
        self.r_safe = self.r_contact + margin_mm

    @classmethod
    def for_maze(cls, maze, layout, **kw):
        return cls(wall_segments_mm(maze, layout), layout.cell_mm, **kw)

    def closest(self, p):
        """Distance from p to every wall, and the unit vectors pointing from each wall to p."""
        p = np.asarray(p, np.float64)
        ab = self.b - self.a
        t = np.clip(((p - self.a) * ab).sum(1) / (ab * ab).sum(1), 0.0, 1.0)
        d = p - (self.a + t[:, None] * ab)
        dist = np.linalg.norm(d, axis=1)
        return dist, d / np.maximum(dist, 1e-9)[:, None]

    def check(self, p, v):
        """(smallest h over the walls in mm, True if command v breaks the condition for any wall)."""
        dist, n = self.closest(p)
        h = dist - self.r_safe
        hdot = n @ np.asarray(v, np.float64)
        return float(h.min()), bool(np.any(hdot < -self.alpha * np.maximum(h, 0.0)))

    def gap(self, p):
        """mm between the Sphero and the nearest drawn wall; negative while they overlap."""
        return float(self.closest(p)[0].min() - self.r_contact)

    def escape(self, p):
        """Unit vector (x, y) pointing out of the wall(s) the Sphero overlaps, or None if it overlaps none
        (or sits exactly on a wall's line, which has no side). At a corner the two walls' directions add,
        each weighted by how far in the Sphero is, so the vector points out of the corner."""
        dist, n = self.closest(p)
        depth = self.r_contact - dist                      # > 0: overlapping that wall
        hit = depth > 0
        if not hit.any():
            return None
        v = (n[hit] * depth[hit, None]).sum(axis=0)
        norm = float(np.linalg.norm(v))
        return None if norm < 1e-6 else v / norm

    def limit(self, p, heading, speed):
        """(the speed to send, a note for the log when it is not the stick's), for a stick command at p.
        While the Sphero overlaps a wall only a heading within ESCAPE_CONE_DEG of straight out of it moves
        it (any other stops it, so it can only back out); otherwise a predicted hit slows it."""
        if speed <= 0:
            return speed, ""
        out = self.escape(p)
        if out is not None:
            ux, uy = heading_vector(heading)
            if ux * out[0] + uy * out[1] < math.cos(math.radians(config.ESCAPE_CONE_DEG)):
                return 0, "in a wall: only away from it"
            return speed, ""
        if not self.check(p, floor_velocity(heading, speed))[1]:
            return speed, ""
        slowed = round(speed * config.HIT_SPEED_FACTOR)
        return slowed, f"slowed to {slowed}"

    def touching(self, p):
        """True if the Sphero overlaps a drawn wall (a wall bump)."""
        return self.gap(p) < 0
