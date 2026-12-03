"""Where the Sphero is on the floor, from the camera.

The Sphero's LED is switched to a bright, saturated colour (config.TRACK_LED_RGB) when it connects,
and the tracker looks for that colour as the camera sees it (config.TRACK_HUE: this camera shows the
BOLT's magenta as violet). A chrome ball on grey carpet has almost no edge for a circle
detector to find (it picked carpet texture instead), but nothing else in the picture is this colour.

The LED is inside the ball, about at its centre. The ball's size on screen is not measured: the
floor calibration says how big a 73 mm ball looks at that spot (ball_radius_px), and the bottom of
the ball, where it touches the floor, is turned into floor millimetres, the same coordinates as the
maze. The ball's centre would land too far away: it is 36 mm up.
"""
import math

import cv2
import numpy as np

from . import config

WORK_HEIGHT = 480            # look for the LED on a copy this many pixels high (full frames are slow)
MIN_SATURATION = 60          # the LED glows saturated even where its centre is blown out to white
MIN_VALUE = 120
MIN_BLOB_PX = 6             # smallest blob (in pixels of the work copy) that counts as the LED


def ball_radius_px(floor, point_mm):
    """How many pixels the Sphero's radius spans when it stands at point_mm."""
    p = np.asarray(point_mm, np.float64)
    (cx, cy), (ex, ey) = floor.project([p, p + [config.SPHERO_MM / 2, 0]])[0]
    return math.hypot(ex - cx, ey - cy)


def find_led(frame, near=None):
    """The LED's blob in a BGR frame -> (x, y) in frame pixels, or None. With several blobs, the one
    closest to `near` (the last position) wins; otherwise the biggest."""
    k = min(1.0, WORK_HEIGHT / frame.shape[0])
    small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else frame
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    lo, hi = config.TRACK_HUE
    mask = ((hsv[:, :, 0] >= lo) & (hsv[:, :, 0] <= hi) & (hsv[:, :, 1] >= MIN_SATURATION)
            & (hsv[:, :, 2] >= MIN_VALUE)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))   # join a glow ring around a white core
    count, _, stats, centres = cv2.connectedComponentsWithStats(mask)
    blobs = [(centres[i], stats[i, cv2.CC_STAT_AREA]) for i in range(1, count)
             if stats[i, cv2.CC_STAT_AREA] >= MIN_BLOB_PX]
    if not blobs:
        return None
    if near is not None:
        centre, _ = min(blobs, key=lambda b: math.hypot(b[0][0] / k - near[0], b[0][1] / k - near[1]))
    else:
        centre, _ = max(blobs, key=lambda b: b[1])
    return float(centre[0] / k), float(centre[1] / k)


class SpheroTracker:
    def __init__(self, frames, smoothing=config.TRACK_SMOOTHING):
        self.frames = frames
        self.smoothing = smoothing
        self.mm = None                               # smoothed floor position
        self.px = None                               # last position in the image

    def locate(self, floor, layout):
        """One detection on the newest frame -> {"px": [x, y, r], "mm": [x, y]}, or None if the
        Sphero's light isn't seen or there is no calibrated floor and maze yet. r is the ball's
        expected radius at that spot, for drawing the ring."""
        if floor is None or layout is None:
            return None
        found = find_led(self.frames.get_frame(), near=self.px)
        if found is None:
            return None
        x, y = found
        self.px = (x, y)
        r = ball_radius_px(floor, floor.to_ground((x, y)))
        gx, gy = (float(v) for v in floor.to_ground((x, y + r)))
        if self.mm is None:
            self.mm = (gx, gy)
        else:
            k = self.smoothing
            self.mm = (k * gx + (1 - k) * self.mm[0], k * gy + (1 - k) * self.mm[1])
        return {"px": [round(x, 1), round(y, 1), round(r, 1)], "mm": [round(v, 1) for v in self.mm]}

    def forget(self):
        self.mm = self.px = None
