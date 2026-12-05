"""Finds the Sphero by its magenta LED and converts its position to floor millimetres."""
import math

import cv2
import numpy as np

from . import config

WORK_HEIGHT = 480
MIN_SATURATION = 60
MIN_VALUE = 120
MIN_BLOB_PX = 6
# helps with the glare
_DARKEN = np.array([255 * (i / 255) ** config.TRACK_DARKEN for i in range(256)]).astype(np.uint8)


def ball_radius_px(floor, point_mm):
    p = np.asarray(point_mm, np.float64)
    (cx, cy), (ex, ey) = floor.project([p, p + [config.SPHERO_MM / 2, 0]])[0]
    return math.hypot(ex - cx, ey - cy)


def find_led(frame, near=None):
    k = min(1.0, WORK_HEIGHT / frame.shape[0])
    small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else frame
    hsv = cv2.cvtColor(cv2.LUT(small, _DARKEN), cv2.COLOR_BGR2HSV)
    lo, hi = config.TRACK_HUE
    mask = ((hsv[:, :, 0] >= lo) & (hsv[:, :, 0] <= hi) & (hsv[:, :, 1] >= MIN_SATURATION)
            & (hsv[:, :, 2] >= MIN_VALUE)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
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
        self.mm = None
        self.px = None # last image position

    def locate(self, floor, layout):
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
