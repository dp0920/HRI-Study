"""Where the Sphero is on the floor, from the camera.

Same method as the team's SpheroDetector (src/reachy/camera.py): Hough circles on a smaller grey
copy of the frame. The difference is the size it looks for: the floor calibration says how big a
73 mm ball looks anywhere in the maze (bigger near the camera, smaller far away), so only circles
of about that size count. A fixed size range misses the Sphero in the far half of the maze.

The bottom of the ball (where it touches the floor) is then turned into floor millimetres, the
same coordinates as the maze. The ball's centre would land too far away: it is 36 mm up.
"""
import math

import cv2
import numpy as np

from . import config

WORK_HEIGHT = 480            # detect on a copy this many pixels high (full frames are slow)
SIZE_SLACK = (0.7, 1.4)      # accept radii this far below / above the expected range


def ball_radius_px(floor, point_mm):
    """How many pixels the Sphero's radius spans when it stands at point_mm."""
    p = np.asarray(point_mm, np.float64)
    (cx, cy), (ex, ey) = floor.project([p, p + [config.SPHERO_MM / 2, 0]])[0]
    return math.hypot(ex - cx, ey - cy)


def radius_range(floor, layout):
    """(smallest, largest) radius the Sphero can have in pixels anywhere on the maze."""
    x0, y0 = layout.origin
    w, d = layout.cols * layout.cell_mm, layout.rows * layout.cell_mm
    radii = [ball_radius_px(floor, p) for p in ((x0, y0), (x0 + w, y0), (x0, y0 + d), (x0 + w, y0 + d))]
    return min(radii) * SIZE_SLACK[0], max(radii) * SIZE_SLACK[1]


def find_ball(frame, r_min, r_max, near=None):
    """Circles of radius r_min..r_max px -> (x, y, r) in frame pixels, or None. With `near` (the
    last position), the candidate closest to it wins; otherwise the strongest."""
    k = min(1.0, WORK_HEIGHT / frame.shape[0])
    small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else frame
    gray = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 5)
    lo = max(2, int(r_min * k))
    circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=max(8, 2 * lo),
                               param1=100, param2=20, minRadius=lo, maxRadius=max(lo + 1, math.ceil(r_max * k)))
    if circles is None:
        return None
    found = circles[0][:5] / k                       # the 5 strongest, back in frame pixels
    if near is not None:
        found = found[np.argsort(np.hypot(found[:, 0] - near[0], found[:, 1] - near[1]))]
    x, y, r = found[0]
    return float(x), float(y), float(r)


class SpheroTracker:
    def __init__(self, frames, smoothing=config.TRACK_SMOOTHING):
        self.frames = frames
        self.smoothing = smoothing
        self.mm = None                               # smoothed floor position
        self.px = None                               # last position in the image

    def locate(self, floor, layout):
        """One detection on the newest frame -> {"px": [x, y, r], "mm": [x, y]}, or None if the
        Sphero isn't found or there is no calibrated floor and maze yet."""
        if floor is None or layout is None:
            return None
        found = find_ball(self.frames.get_frame(), *radius_range(floor, layout), near=self.px)
        if found is None:
            return None
        x, y, r = found
        self.px = (x, y)
        gx, gy = (float(v) for v in floor.to_ground((x, y + r)))
        if self.mm is None:
            self.mm = (gx, gy)
        else:
            k = self.smoothing
            self.mm = (k * gx + (1 - k) * self.mm[0], k * gy + (1 - k) * self.mm[1])
        return {"px": [round(x, 1), round(y, 1), round(r, 1)], "mm": [round(v, 1) for v in self.mm]}

    def forget(self):
        self.mm = self.px = None
