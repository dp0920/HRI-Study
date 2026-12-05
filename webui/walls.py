"""The wall rule: the Sphero may approach a wall only as fast as it could still stop. It slides along walls and can't pass through."""
import math

import numpy as np

from . import config
from .drive import floor_velocity

STRAIGHT_IN = 0.15 # pushing almost straight at a wall stops rather than slides


def runs(walls):
    out, start = [], None
    for i, wall in enumerate(list(walls) + [False]):
        if wall and start is None:
            start = i
        elif not wall and start is not None:
            out.append((start, i))
            start = None
    return out


def wall_segments_mm(maze, layout):
    cell = layout.cell_mm
    x0, y0 = layout.origin
    depth = maze.rows * cell

    def ground(c, r):
        return (x0 + c * cell, y0 + depth - r * cell)

    ends = [(ground(a, r), ground(b, r)) for r, line in enumerate(maze.h) for a, b in runs(line)]
    ends += [(ground(c, a), ground(c, b)) for c in range(maze.cols + 1)
             for a, b in runs(row[c] for row in maze.v)]
    return np.array(ends, np.float64).reshape(-1, 2, 2)


class Walls:
    def __init__(self, segments, cell_mm, reaction_s=config.WALL_REACTION_S, margin_mm=config.WALL_MARGIN_MM):
        self.a, self.b = segments[:, 0], segments[:, 1]
        ab = self.b - self.a
        self.unit_normal = np.stack([-ab[:, 1], ab[:, 0]], axis=1) / np.linalg.norm(ab, axis=1)[:, None]
        self.reaction_s = reaction_s
        self.contact = config.SPHERO_MM / 2 + config.WALL_FRAC * cell_mm / 2
        self.clearance = self.contact + margin_mm # where it should stop
        self.side = None
        self.p = None
        self.vel = np.zeros(2) # measured velocity, mm/s
        self.t = None

    @classmethod
    def for_maze(cls, maze, layout, **kw):
        return cls(wall_segments_mm(maze, layout), layout.cell_mm, **kw)


    def see(self, p, now):
        """Update position, velocity and wall sides from a camera fix."""
        p = np.asarray(p, np.float64)
        jumped = self.p is None or np.linalg.norm(p - self.p) > config.WALL_JUMP_MM
        if not jumped and 0 < now - self.t <= config.TRACK_LOST_S:
            k = config.VELOCITY_SMOOTHING
            self.vel = k * (p - self.p) / (now - self.t) + (1 - k) * self.vel
        else:
            self.vel = np.zeros(2)
        self.p, self.t = p, now
        dist, _, side_now, _ = self._geometry(p)
        if self.side is None or jumped:
            self.side = side_now
        else:
            self.side = np.where(dist >= self.contact, side_now, self.side)

    def forget(self):
        self.p, self.t, self.vel = None, None, np.zeros(2)

    def _geometry(self, p):
        ab = self.b - self.a
        t = np.clip(((p - self.a) * ab).sum(1) / (ab * ab).sum(1), 0.0, 1.0)
        d = p - (self.a + t[:, None] * ab)
        dist = np.linalg.norm(d, axis=1)
        side_now = np.where(((p - self.a) * self.unit_normal).sum(1) >= 0, 1, -1)
        return dist, d / np.maximum(dist, 1e-9)[:, None], side_now, (t > 0) & (t < 1)

    def _signed(self, p):
        dist, n, side_now, inside = self._geometry(p)
        if self.side is None:
            return dist, n
        crossed = inside & (side_now != self.side)
        return (np.where(crossed, -dist, dist),
                np.where(crossed[:, None], self.unit_normal * self.side[:, None], n))


    def command(self, heading, speed):
        if self.p is None or heading is None or speed <= 0:
            return heading, speed, False
        v = np.array(floor_velocity(heading, speed))
        ahead = self.p + self.vel * self.reaction_s
        dist, n = self._signed(ahead)
        max_in = np.maximum(dist - self.clearance, 0.0) / self.reaction_s   # allowed speed toward each wall
        if np.all(n @ v >= -max_in):
            return heading, speed, False
        v = self._cut(v, n, max_in)
        asked, left = speed * config.MM_PER_S_PER_SPEED, float(np.linalg.norm(v))
        stick = np.array(floor_velocity(heading, speed)) / asked
        turned = left > 1e-6 and (v / left) @ stick < 0.7      # what's left points well away from the stick
        if np.any(-(n @ v) - max_in > 1.0) or (turned and left < STRAIGHT_IN * asked):
            left = 0.0                         # into a corner, or straight at a wall: stop, don't slide sideways
        if left <= 1e-6:
            return heading, 0, True
        slide_min = config.SLIDE_MIN_SPEED * config.MM_PER_S_PER_SPEED
        u = v / left
        mm_s = min(asked, self._safe_along(u, n, max_in), max(left, slide_min))
        if mm_s < slide_min:
            active = -(n @ v) >= max_in - 1.0
            side = self._cut(v, n, np.where(active, 0.0, max_in))
            if np.linalg.norm(side) > 1e-6:
                u2 = side / np.linalg.norm(side)
                mm_s2 = min(asked, self._safe_along(u2, n, max_in), slide_min)
                if mm_s2 > mm_s:
                    u, mm_s = u2, mm_s2
        new_speed = int(mm_s / config.MM_PER_S_PER_SPEED)
        if new_speed <= 0:
            return heading, 0, True
        return round(math.degrees(math.atan2(u[0], u[1]))) % 360, new_speed, True

    @staticmethod
    def _cut(v, n, max_in):
        v = v.copy()
        for _ in range(10):
            excess = -(n @ v) - max_in
            i = int(np.argmax(excess))
            if excess[i] <= 1e-6:
                break
            v += excess[i] * n[i]
        return v

    @staticmethod
    def _safe_along(u, n, max_in):
        toward = n @ u < -1e-6
        return float((max_in[toward] / -(n[toward] @ u)).min()) if toward.any() else math.inf

    def gap(self, p=None):
        p = self.p if p is None else np.asarray(p, np.float64)
        return None if p is None else float(self._signed(p)[0].min() - self.contact)
