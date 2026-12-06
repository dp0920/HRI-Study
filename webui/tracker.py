"""Finds the Sphero by its red LED, in screen pixels."""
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


def find_led(frame, near=None):
    """The LED's (x, y, radius) in frame pixels, or None. Prefers the blob nearest `near`, else the biggest."""
    k = min(1.0, WORK_HEIGHT / frame.shape[0])
    small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else frame
    hsv = cv2.cvtColor(cv2.LUT(small, _DARKEN), cv2.COLOR_BGR2HSV)
    hue, lo, hi = hsv[:, :, 0], *config.TRACK_HUE
    in_hue = (hue >= lo) & (hue <= hi) if lo <= hi else (hue >= lo) | (hue <= hi)
    mask = (in_hue & (hsv[:, :, 1] >= MIN_SATURATION) & (hsv[:, :, 2] >= MIN_VALUE)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    blobs = [(centers[i], stats[i, cv2.CC_STAT_AREA]) for i in range(1, count)
             if stats[i, cv2.CC_STAT_AREA] >= MIN_BLOB_PX]
    if not blobs:
        return None
    if near is not None:
        center, area = min(blobs, key=lambda b: math.hypot(b[0][0] / k - near[0], b[0][1] / k - near[1]))
    else:
        center, area = max(blobs, key=lambda b: b[1])
    return float(center[0] / k), float(center[1] / k), math.sqrt(area / math.pi) / k


class SpheroTracker:
    def __init__(self, frames, smoothing=config.TRACK_SMOOTHING):
        self.frames = frames
        self.smoothing = smoothing
        self.px = None                # smoothed (x, y) in frame pixels

    def locate(self):
        """Find the Sphero in the newest frame: {"px": [x, y, radius]}, or None."""
        found = find_led(self.frames.get_frame(), near=self.px)
        if found is None:
            return None
        x, y, r = found
        if self.px is not None:
            k = self.smoothing
            x, y = k * x + (1 - k) * self.px[0], k * y + (1 - k) * self.px[1]
        self.px = (x, y)
        return {"px": [round(x, 1), round(y, 1), round(max(r, 8.0), 1)]}

    def forget(self):
        self.px = None
