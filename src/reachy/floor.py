"""Ground-plane geometry for drawing the maze in perspective on the floor.

No robot or camera imports, so it can be tested on its own (see test.py).

Ground coordinates are millimetres on the floor: x = left-to-right as the camera sees it,
y = distance away from the camera. H maps ground (x, y, 1) -> image pixels (homogeneous).
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np


def camera_homography(f, pitch, height, cx, cy):
    """Ground (mm: x right, y away, origin under the camera) -> image px, for a camera `height` mm up,
    pitched down by `pitch` radians, with no roll, focal length f px and the principal point (cx, cy)."""
    c, s = math.cos(pitch), math.sin(pitch)
    return np.array([[f, cx * c, cx * s * height],
                     [0.0, -f * s + cy * c, f * c * height + cy * s * height],
                     [0.0, c, s * height]], np.float64)


def _project(H, pts):
    q = (H @ np.column_stack([pts, np.ones(len(pts))]).T).T
    return q[:, :2] / q[:, 2:3], q[:, 2]


def _reference_in_ground(local, tx, ty, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return local @ np.array([[c, s], [-s, c]]) + [tx, ty]


def _camera_residual(theta, local, img, cx, cy):
    f, pitch, height, tx, ty, yaw = theta
    px, w = _project(camera_homography(f, pitch, height, cx, cy), _reference_in_ground(local, tx, ty, yaw))
    r = (px - img).ravel()
    return r + 1e4 if np.any(w <= 0) else r


def _levenberg_marquardt(theta, local, img, cx, cy, focal_range, iterations=60):
    theta = np.array(theta, np.float64)
    step_scale = np.array([100.0, 0.02, 20.0, 5.0, 5.0, 0.02]) * 1e-2    # for the numeric Jacobian
    lo = np.array([focal_range[0], -0.6, 30.0, -1e5, 1.0, -10.0])
    hi = np.array([focal_range[1], 1.5, 8000.0, 1e5, 1e5, 10.0])
    r = _camera_residual(theta, local, img, cx, cy)
    cost, damping = float(r @ r), 1e-2
    for _ in range(iterations):
        J = np.empty((len(r), len(theta)))
        for k in range(len(theta)):
            d = np.zeros(len(theta))
            d[k] = step_scale[k]
            J[:, k] = (_camera_residual(theta + d, local, img, cx, cy) - r) / d[k]
        A, g = J.T @ J, J.T @ r
        improved = False
        for _ in range(8):
            try:
                step = np.linalg.solve(A + damping * np.diag(np.diag(A) + 1e-9), -g)
            except np.linalg.LinAlgError:
                damping *= 10
                continue
            trial = np.clip(theta + step, lo, hi)
            r2 = _camera_residual(trial, local, img, cx, cy)
            if float(r2 @ r2) < cost:
                theta, r, cost, damping, improved = trial, r2, float(r2 @ r2), max(damping / 5, 1e-9), True
                break
            damping *= 10
        if not improved or cost < 1e-12:
            break
    return theta, math.sqrt(cost / len(r))


# A wide-angle 1920 px camera has a focal length of roughly 500-1800 px (110 down to 55 degrees across).
# Without a limit, a small reference lets the fit pick a telephoto lens, which has almost no perspective.
FOCAL_RANGE_PX = (450.0, 1800.0)


def fit_camera(local, img, fw, fh, focal_range=FOCAL_RANGE_PX):
    """Fit a camera with no roll to a reference's 4 corners.

    local: (4, 2) corners in mm around the reference's centre, in the same order as img (4, 2) px.
    Unknowns: focal length, tilt, height, and the reference's position and turn on the floor.
    focal_range: the focal lengths (px) the camera may have.
    Returns (H, centre, rms) in the camera's own ground axes (x across the view, y away, origin under
    the camera), or None if nothing sensible fits. The principal point is the image centre."""
    cx, cy = fw / 2, fh / 2
    if local.shape != (4, 2) or img.shape != (4, 2):
        return None
    pixel_centre = img.mean(axis=0)
    pitches = [math.radians(d) for d in (-15, 0, 10, 20, 30, 40, 55)]
    starts = []
    for f in np.geomspace(focal_range[0], focal_range[1], 4):
        for tilt in pitches:
            for height in (200.0, 350.0, 600.0, 1000.0, 1600.0):
                try:
                    g = np.linalg.inv(camera_homography(f, tilt, height, cx, cy)) @ [*pixel_centre, 1.0]
                except np.linalg.LinAlgError:
                    continue
                if g[2] == 0 or g[1] / g[2] <= 0:
                    continue
                for yaw in (0.0, math.pi / 2, math.pi, -math.pi / 2):
                    theta = [f, tilt, height, g[0] / g[2], g[1] / g[2], yaw]
                    r = _camera_residual(theta, local, img, cx, cy)
                    starts.append((float(r @ r), theta))
    starts.sort(key=lambda s: s[0])
    best = None
    for _, theta in starts[:8]:
        fitted, rms = _levenberg_marquardt(theta, local, img, cx, cy, focal_range)
        if best is None or rms < best[1]:
            best = (fitted, rms)
    if best is None:
        return None
    (f, pitch, height, tx, ty, _), rms = best
    return camera_homography(f, pitch, height, cx, cy), (float(tx), float(ty)), rms


@dataclass(frozen=True)
class MazeLayout:
    """Where a maze of cols x rows cells sits on the floor. origin = ground position of the
    near-left corner (mm). entrance_col is the column of the far-row cell the maze starts in (the
    cell a Sphero stands in; 0 = far-left)."""
    cols: int
    rows: int
    cell_mm: float
    origin: tuple
    entrance_col: int = 0


class FloorPlane:
    FRAME_MARGIN = 0.03        # maze corners stay this fraction of the frame height inside the frame
    HORIZON_MARGIN = 0.05      # ... and at least this fraction of the frame height below the horizon
    MIN_FAR_CELL_PX = 16       # the farthest row of cells must still be at least this tall on screen

    def __init__(self, H, ref_center_mm):
        """H: ground (mm) -> image px. ref_center_mm: a ground point known to be floor."""
        self.H = H
        self.ref_center_mm = ref_center_mm
        self._H_inv = np.linalg.inv(H)
        self._horizon = self._H_inv.T @ np.array([0.0, 0.0, 1.0])
        px, _ = self.project([ref_center_mm])
        self._floor_sign = 1.0 if self._horizon @ [px[0, 0], px[0, 1], 1.0] >= 0 else -1.0

    @classmethod
    def from_clicks(cls, clicks, ref_w_mm, ref_d_mm, frame_size=None):
        """FloorPlane from 4 clicks on a floor rectangle of known size, or None if the clicks
        make no sense.

        Click order: near-left, near-right, far-right, far-left (as seen in the image).
        ref_w_mm is the rectangle's left-right size, ref_d_mm its size away from the camera.
        frame_size (width, height) in pixels turns on the camera-model fit (see _from_points).
        """
        pts = np.float32(clicks)
        if pts.shape != (4, 2):
            return None
        for i in range(4):                                # must be convex, in the order above
            a, b, c = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
            if (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) >= 0:
                return None
        ground = np.float32([[0, 0], [ref_w_mm, 0], [ref_w_mm, ref_d_mm], [0, ref_d_mm]])
        return cls._from_points(ground, pts, (ref_w_mm / 2, ref_d_mm / 2), frame_size)

    @classmethod
    def from_marker(cls, corners, side_mm, frame_size=None):
        """FloorPlane from a square ArUco marker of known size lying flat on the floor, or None.

        corners: the 4 corners found in the picture, in the marker's own order (OpenCV's: top-left,
        top-right, bottom-right, bottom-left of the printed marker). side_mm: the black square's side.
        The marker can be turned any way on the floor: the axes are levelled afterwards."""
        pts = np.float32(corners)
        if pts.shape != (4, 2) or side_mm <= 0:
            return None
        s = float(side_mm)
        ground = np.float32([[0, s], [s, s], [s, 0], [0, 0]])    # seen from above: x right, y up the page
        return cls._from_points(ground, pts, (s / 2, s / 2), frame_size)

    # The camera-model fit is accepted if it reproduces the 4 corners to within this many pixels (rms).
    # Hand-click noise of 5 px leaves about 4 px; a picture rolled by 5 degrees leaves about 5.
    MODEL_FIT_MAX_RMS_PX = 5.0

    @classmethod
    def _from_points(cls, ground, pts, center, frame_size=None):
        """With frame_size, fit a camera with no roll (focal length, tilt, height, and where the
        reference lies) to the 4 corners. Then lines across the view come out exactly level and the
        floor keeps a camera's perspective, however the clicks were scattered. If the corners do not
        fit such a camera (a rolled phone, a bad click, a strongly distorted lens) or there is no
        frame_size, the plain homography through the 4 points is used, with its axes levelled."""
        if frame_size is not None:
            fit = fit_camera(np.asarray(ground, np.float64) - np.asarray(center), np.asarray(pts, np.float64),
                             *frame_size)
            if fit is not None and fit[2] <= cls.MODEL_FIT_MAX_RMS_PX:
                H, ref_center, _ = fit
                return cls(H, ref_center)
        H = cv2.getPerspectiveTransform(ground, pts).astype(np.float64)
        if (H @ [center[0], center[1], 1])[2] < 0:        # keep w > 0 for points in front of the camera
            H = -H
        H, center = cls._levelled(H, center)
        return cls(H, center)

    @staticmethod
    def _levelled(H, center):
        """Turn the ground axes about the vertical so x runs across the camera's view, whatever angle
        the sheet was laid at. The clicks fix the floor plane but also give its x axis the sheet's
        direction, so a sheet a few degrees off square made every maze line slant (or no maze fit).
        The camera does not roll, so a floor line across the view is level in the picture. Here x is
        the ground direction whose line through `center` is exactly level; lines parallel to it stay
        close to level. Returns the new H and `center` in the new axes."""
        def row(g):                                    # image row of ground point g
            q = H @ np.array([g[0], g[1], 1.0])
            return q[1] / q[2], q[0] / q[2]

        c = np.asarray(center, np.float64)
        eps = 1.0
        grad = np.array([(row(c + [eps, 0])[0] - row(c - [eps, 0])[0]) / (2 * eps),
                         (row(c + [0, eps])[0] - row(c - [0, eps])[0]) / (2 * eps)])
        if math.hypot(*grad) < 1e-12:
            return H, tuple(float(v) for v in c)
        theta = math.atan2(grad[0], -grad[1])          # x along the direction where the row does not change
        for turn in (0.0, math.pi):                    # the sign is free: pick x pointing to the right
            cs, sn = math.cos(theta + turn), math.sin(theta + turn)
            R = np.array([[cs, -sn, 0.0], [sn, cs, 0.0], [0.0, 0.0, 1.0]])
            new_center = R[:2, :2].T @ c
            H2 = H @ R
            q0, q1 = (H2 @ [new_center[0] + dx, new_center[1], 1.0] for dx in (0.0, 100.0))
            if q1[0] / q1[2] > q0[0] / q0[2]:
                break
        return H2, (float(new_center[0]), float(new_center[1]))

    # ---------- projection ----------
    def project(self, pts_mm):
        """Ground points (N, 2) in mm -> (pixels (N, 2), homogeneous w (N,)). w <= 0 means behind the camera."""
        p = np.asarray(pts_mm, np.float64).reshape(-1, 2)
        q = (self.H @ np.column_stack([p, np.ones(len(p))]).T).T
        w = q[:, 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            px = q[:, :2] / w[:, None]
        return px, w

    def to_ground(self, px):
        """Image pixel (x, y) -> ground point (x_mm, y_mm)."""
        g = self._H_inv @ [px[0], px[1], 1.0]
        return g[:2] / g[2]

    # ---------- on screen ----------
    def points_on_screen_floor(self, pts_mm, fw, fh):
        """True if every ground point is in front of the camera, inside the frame (with margin)
        and below the horizon (with margin)."""
        px, w = self.project(pts_mm)
        if np.any(w <= 1e-9) or not np.all(np.isfinite(px)):
            return False
        mx = self.FRAME_MARGIN * fh
        if np.any(px[:, 0] < mx) or np.any(px[:, 0] > fw - mx):
            return False
        if np.any(px[:, 1] < mx) or np.any(px[:, 1] > fh - mx):
            return False
        a, b, c = self._horizon
        dist = self._floor_sign * (a * px[:, 0] + b * px[:, 1] + c) / np.hypot(a, b)   # px below the horizon
        return bool(np.all(dist >= self.HORIZON_MARGIN * fh))

    # ---------- layout ----------
    def floor_point_from_pixel(self, px, min_below_px=2.0):
        """Ground y (mm, away from camera) of the floor point under image pixel px, or None if the
        pixel is not on the floor side of the horizon (e.g. it was clicked on the wall)."""
        a, b, c = self._horizon
        dist = self._floor_sign * (a * px[0] + b * px[1] + c) / np.hypot(a, b)
        return float(self.to_ground(px)[1]) if dist >= min_below_px else None

    def place_maze(self, cols, rows, cell_mm, entrance_col, ref_depth_mm, gap_mm, fw, fh, y_max_mm=None):
        """A fixed cols x rows maze lying just beyond the reference (marker or rectangle): centred
        left-right on it, with its near edge gap_mm past the reference's far edge. The same reference
        always gives the same place on the floor. Returns a MazeLayout, or None if the maze does not
        fit on the visible floor (or reaches past y_max_mm)."""
        cx, cy = self.ref_center_mm
        x0, y_near = cx - cols * cell_mm / 2, cy + ref_depth_mm / 2 + gap_mm
        if not self.maze_fits(x0, y_near, cols, rows, cell_mm, fw, fh, y_max_mm):
            return None
        return MazeLayout(cols, rows, cell_mm, (x0, y_near), entrance_col)

    def maze_fits(self, x0, y_near, cols, rows, cell_mm, fw, fh, y_max_mm=None):
        """True if a cols x rows maze with its near-left corner at ground (x0, y_near) mm is
        entirely on the visible floor, with its farthest row of cells still big enough on screen."""
        if y_max_mm is not None and y_near + rows * cell_mm > y_max_mm:
            return False
        w_mm, d_mm = cols * cell_mm, rows * cell_mm
        corners = [(x0, y_near), (x0 + w_mm, y_near),
                   (x0 + w_mm, y_near + d_mm), (x0, y_near + d_mm)]
        if not self.points_on_screen_floor(corners, fw, fh):
            return False
        x_mid = x0 + w_mm / 2
        far_row, _ = self.project([(x_mid, y_near + d_mm), (x_mid, y_near + d_mm - cell_mm)])
        return bool(abs(far_row[0][1] - far_row[1][1]) >= self.MIN_FAR_CELL_PX)   # tall on screen, not slanted
