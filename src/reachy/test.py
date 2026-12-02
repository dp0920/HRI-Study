"""Unit tests that need no camera, robot or phone. Run from anywhere:

    python src/reachy/test.py            (or: cd src/reachy && python -m unittest)

The perspective tests simulate a camera (known height, pitch and focal length), "click" a floor
rectangle through it, and check that the maze stays on screen and below the true horizon. Set
MAZE_TEST_IMAGES=some_folder to also save each simulated view as a PNG to look at.
"""
import math
import os
import sys
import types
import unittest
from unittest import mock

import cv2
import numpy as np

from camera import Camera, Head, IPhoneCamera, WebcamSource
from floor import FloorPlane, PerspectiveRenderer
from maze import Maze
from maze_ar import MazeARApp

FW, FH = 1920, 1080
REF_W, REF_D = 279.4, 215.9           # US letter, landscape
SPHERO_MM = 73


class SimulatedCamera:
    """A camera `height_mm` up, looking down by `pitch_deg`, with focal length `f` (pixels)."""

    def __init__(self, pitch_deg, height_mm, f):
        self.pitch_deg, self.height_mm, self.f = pitch_deg, height_mm, f

    def homography(self):
        """The true ground (mm) -> image (px) mapping."""
        t = math.radians(self.pitch_deg)
        s, c = math.sin(t), math.cos(t)
        cx, cy, f, h = FW / 2, FH / 2, self.f, self.height_mm
        return np.array([[f, cx * c, cx * s * h],
                         [0, f * -s + cy * c, f * c * h + cy * s * h],
                         [0, c, s * h]], np.float64)

    def clicks(self, y_ref, noise_px, rng, sheet_deg=0.0):
        """Where a person would click the 4 corners of the sheet lying y_ref mm out, centred, turned
        by sheet_deg on the floor."""
        x0 = -REF_W / 2
        corners = [(x0, y_ref), (x0 + REF_W, y_ref), (x0 + REF_W, y_ref + REF_D), (x0, y_ref + REF_D)]
        t = math.radians(sheet_deg)
        centre = np.array([0.0, y_ref + REF_D / 2])
        turn = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
        corners = [tuple(centre + turn @ (np.array(c) - centre)) for c in corners]
        px, _ = FloorPlane(self.homography(), (0, y_ref)).project(corners)
        return px + rng.normal(0, noise_px, px.shape)


class FloorPerspectiveTests(unittest.TestCase):
    # (name, pitch deg, height mm, focal px, cell size in spheros, sheet distance mm, click noise px)
    CASES = [("base", 26, 610, 1000, 2.5, 900, 1.0),
             ("wide_lens", 26, 610, 700, 2.5, 900, 1.0),
             ("shallow_pitch", 15, 610, 1000, 2.5, 1100, 1.0),
             ("small_cells", 26, 610, 1000, 1.5, 900, 1.0),
             ("big_cells", 26, 610, 1000, 4.0, 900, 1.0)]

    def build(self, name, pitch, height, f, k, y_ref, noise, relax=False, wall_row=None):
        """Calibrate from simulated clicks, lay out a maze and draw it. Returns what the tests check."""
        camera = SimulatedCamera(pitch, height, f)
        limits = dict(aspect_range=(0.01, 100.0), min_far_cell_px=0, max_cells=80) if relax else {}
        floor = FloorPlane.from_clicks(camera.clicks(y_ref, noise, np.random.default_rng(0)),
                                       REF_W, REF_D, **limits)
        self.assertIsNotNone(floor, f"{name}: clicks rejected")
        y_max = None
        if wall_row is not None:
            y_max = floor.floor_point_from_pixel((FW / 2, wall_row))
            self.assertIsNotNone(y_max, f"{name}: wall click rejected")
        layout = floor.layout_maze(FW, FH, k * SPHERO_MM, y_max)
        self.assertIsNotNone(layout, f"{name}: no maze fits")
        layer = PerspectiveRenderer(floor).render((FH, FW, 3), Maze(layout.cols, layout.rows, seed=1), layout)
        true_horizon = FloorPlane(camera.homography(), (REF_W / 2, REF_D / 2)).horizon_y(FW / 2)
        self.save_image(name, layer, true_horizon, wall_row)
        return floor, layout, layer, true_horizon

    @staticmethod
    def save_image(name, layer, horizon_row, wall_row):
        folder = os.environ.get("MAZE_TEST_IMAGES")
        if not folder:
            return
        img = np.full((FH, FW, 3), 90, np.uint8)
        mask = layer.any(axis=2)
        img[mask] = layer[mask]
        cv2.line(img, (0, int(horizon_row)), (FW, int(horizon_row)), (0, 0, 255), 2)
        if wall_row is not None:
            cv2.line(img, (0, wall_row), (FW, wall_row), (255, 128, 0), 2)
        os.makedirs(folder, exist_ok=True)
        cv2.imwrite(os.path.join(folder, f"view_{name}.png"), img)

    @staticmethod
    def top_row(layer):
        """First image row that has any maze line in it."""
        return int(np.nonzero(layer.any(axis=(1, 2)))[0].min())

    def test_maze_lines_do_not_slant_when_the_sheet_is_laid_crooked(self):
        """The camera has no roll, so lines across the view must come out level however the sheet
        sits on the floor. Click noise tilts the estimated horizon a little (about 1 degree for half
        a pixel on a sheet this small), so the allowed slant grows with it."""
        camera = SimulatedCamera(26, 610, 1000)
        for noise, allowed in ((0.0, 2), (0.5, 40)):
            for degrees in (0, 5, -8, 15):
                with self.subTest(noise=noise, sheet_deg=degrees):
                    clicks = camera.clicks(900, noise, np.random.default_rng(0), sheet_deg=degrees)
                    floor = FloorPlane.from_clicks(clicks, REF_W, REF_D)
                    layout = floor.layout_maze(FW, FH, 2.5 * SPHERO_MM)
                    self.assertIsNotNone(layout)
                    x0, y0 = layout.origin
                    w, d = layout.cols * layout.cell_mm, layout.rows * layout.cell_mm
                    (nl, nr, fr, fl), _ = floor.project([(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)])
                    self.assertLessEqual(abs(nl[1] - nr[1]), allowed, "near wall slants")
                    self.assertLessEqual(abs(fl[1] - fr[1]), allowed, "far wall slants")
                    self.assertGreater(nr[0], nl[0])
                    self.assertLess(fl[1], nl[1])              # far is higher in the picture

    def test_a_fixed_maze_lies_just_beyond_the_reference_and_always_in_the_same_place(self):
        camera = SimulatedCamera(26, 610, 1000)
        cell = 1.5 * SPHERO_MM
        gap = 80.0
        layouts = []
        for seed in range(4):                                     # different click noise, same sheet
            clicks = camera.clicks(900, 0.5, np.random.default_rng(seed))
            floor = FloorPlane.from_clicks(clicks, REF_W, REF_D, frame_size=(FW, FH))
            layout = floor.place_maze(6, 6, cell, 0, REF_D, gap, FW, FH)
            self.assertIsNotNone(layout, seed)
            cx, cy = floor.ref_center_mm
            x0, y0 = layout.origin
            self.assertAlmostEqual(x0 + 6 * cell / 2, cx, places=6)             # centred on the reference
            self.assertAlmostEqual(y0, cy + REF_D / 2 + gap, places=6)          # just beyond its far edge
            self.assertEqual((layout.cols, layout.rows, layout.cell_mm), (6, 6, cell))
            layouts.append(layout)
        # relative to the reference it is identical every time: only the reference's own position varies
        self.assertEqual({(l.cols, l.rows, round(l.cell_mm, 6)) for l in layouts}, {(6, 6, cell)})

    def test_a_fixed_maze_that_does_not_fit_on_the_floor_is_refused(self):
        camera = SimulatedCamera(26, 610, 1000)
        clicks = camera.clicks(900, 0.5, np.random.default_rng(0))
        floor = FloorPlane.from_clicks(clicks, REF_W, REF_D, frame_size=(FW, FH))
        cell = 1.5 * SPHERO_MM
        self.assertIsNotNone(floor.place_maze(6, 6, cell, 0, REF_D, 80.0, FW, FH))
        self.assertIsNone(floor.place_maze(30, 30, cell, 0, REF_D, 80.0, FW, FH))       # far too big
        self.assertIsNone(floor.place_maze(6, 6, cell, 0, REF_D, 5000.0, FW, FH))       # way past the horizon
        self.assertIsNone(floor.place_maze(6, 6, cell, 0, REF_D, 80.0, FW, FH, y_max_mm=floor.ref_center_mm[1] + 300))

    def test_camera_fit_makes_lines_exactly_level_and_survives_noisy_clicks(self):
        """With the frame size, the floor is a roll-free camera fitted to the clicks: lines across the
        view are level to the pixel, and a maze is found even where the plain 4-point homography,
        thrown by click noise, finds none."""
        camera = SimulatedCamera(26, 610, 1000)
        for noise in (0.5, 1.0, 2.0, 3.0):
            for degrees in (0, 15):
                for seed in range(4):
                    with self.subTest(noise=noise, sheet_deg=degrees, seed=seed):
                        clicks = camera.clicks(900, noise, np.random.default_rng(seed), sheet_deg=degrees)
                        floor = FloorPlane.from_clicks(clicks, REF_W, REF_D, frame_size=(FW, FH))
                        layout = floor.layout_maze(FW, FH, 2.5 * SPHERO_MM)
                        self.assertIsNotNone(layout)
                        x0, y0 = layout.origin
                        w, d = layout.cols * layout.cell_mm, layout.rows * layout.cell_mm
                        (nl, nr, fr, fl), _ = floor.project([(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)])
                        self.assertLess(abs(nl[1] - nr[1]), 0.01)
                        self.assertLess(abs(fl[1] - fr[1]), 0.01)
                        self.assertGreater(nr[0], nl[0])
                        self.assertLess(fl[1], nl[1])
                        self.assertGreater(fr[0] - fl[0], 0)              # the far side is not mirrored

    def test_camera_fit_reproduces_the_clicked_sheet(self):
        camera = SimulatedCamera(26, 610, 1000)
        clicks = camera.clicks(900, 0.5, np.random.default_rng(0), sheet_deg=10)
        floor = FloorPlane.from_clicks(clicks, REF_W, REF_D, frame_size=(FW, FH))
        cx, cy = floor.ref_center_mm
        sheet = [(cx + dx * REF_W / 2, cy + dy * REF_D / 2) for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        # the fitted floor puts the sheet back where it was clicked, to within the click noise
        turned = None
        for yaw in np.radians(np.arange(-45, 46, 0.5)):
            c, s = math.cos(yaw), math.sin(yaw)
            pts = [(cx + c * dx * REF_W / 2 - s * dy * REF_D / 2, cy + s * dx * REF_W / 2 + c * dy * REF_D / 2)
                   for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            px, _ = floor.project(pts)
            err = np.abs(px - np.array(clicks)).max()
            if turned is None or err < turned:
                turned = err
        self.assertLess(turned, 3.0)

    def test_a_rolled_camera_falls_back_to_the_plain_homography(self):
        """The model has no roll. If the picture is rolled (a phone held crooked) it cannot fit the
        corners, so the exact 4-point homography is used instead of a wrong floor."""
        camera = SimulatedCamera(26, 610, 1000)
        clicks = camera.clicks(900, 0.0, np.random.default_rng(0))
        a = math.radians(12)
        turn = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        centre = np.array([FW / 2, FH / 2])
        rolled = (np.asarray(clicks) - centre) @ turn.T + centre
        floor = FloorPlane.from_clicks(rolled, REF_W, REF_D, frame_size=(FW, FH))
        self.assertIsNotNone(floor)
        cx, cy = floor.ref_center_mm
        # the exact homography maps the sheet's corners (in the levelled axes) onto the clicks
        best = min(np.abs(floor.project([(cx + math.cos(t) * dx * REF_W / 2 - math.sin(t) * dy * REF_D / 2,
                                          cy + math.sin(t) * dx * REF_W / 2 + math.cos(t) * dy * REF_D / 2)
                                         for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])[0] - rolled).max()
                   for t in np.radians(np.arange(-60, 61, 0.25)))
        self.assertLess(best, 1.0)

    def test_maze_stays_below_the_true_horizon(self):
        for case in self.CASES:
            with self.subTest(case=case[0]):
                floor, layout, layer, horizon = self.build(*case)
                self.assertGreater(self.top_row(layer), horizon)
                x0, y0 = layout.origin
                w, d = layout.cols * layout.cell_mm, layout.rows * layout.cell_mm
                corners, depth = floor.project([(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)])
                self.assertTrue(np.all(depth > 0), "a corner is behind the camera")
                self.assertTrue(np.all((corners[:, 0] > 0) & (corners[:, 0] < FW)
                                       & (corners[:, 1] > 0) & (corners[:, 1] < FH)), "a corner is off screen")

    def test_horizon_is_what_limits_the_maze(self):
        """With the size caps lifted and the horizon mid-frame, the maze grows until the horizon margin."""
        floor, layout, layer, horizon = self.build("horizon_limits", 5, 610, 1000, 2.5, 1100, 0.3, relax=True)
        self.assertGreater(self.top_row(layer), horizon)
        x0, y0 = layout.origin
        d = layout.rows * layout.cell_mm
        top = floor.project([(x0, y0 + d)])[0][0, 1]
        far_row = floor.project([(0, y0 + d), (0, y0 + d - layout.cell_mm)])[0]
        far_cell_px = np.linalg.norm(far_row[0] - far_row[1])
        slack = top - (floor.horizon_y(FW / 2) + FloorPlane.HORIZON_MARGIN * FH)
        self.assertGreaterEqual(slack, -1)                   # never closer than the margin
        self.assertLessEqual(slack, 2 * far_cell_px)         # and no more than ~2 rows short of it

    def test_maze_stops_at_the_wall(self):
        _, layout, layer, _ = self.build("wall", 26, 610, 1000, 2.5, 900, 1.0, wall_row=400)
        self.assertGreaterEqual(self.top_row(layer), 400 - 3)    # line thickness can poke out a pixel or two
        _, free, _, _ = self.build("no_wall", 26, 610, 1000, 2.5, 900, 1.0)
        self.assertLess(layout.rows, free.rows)                  # the wall really did shorten it

    def test_clicks_in_the_wrong_order_are_rejected(self):
        clicks = SimulatedCamera(26, 610, 1000).clicks(900, 0.0, np.random.default_rng(0))
        self.assertIsNotNone(FloorPlane.from_clicks(clicks, REF_W, REF_D))
        self.assertIsNone(FloorPlane.from_clicks(clicks[[1, 0, 3, 2]], REF_W, REF_D))    # left and right swapped
        self.assertIsNone(FloorPlane.from_clicks(clicks[:3], REF_W, REF_D))              # too few

    def test_a_click_above_the_horizon_is_not_floor(self):
        floor = FloorPlane.from_clicks(SimulatedCamera(26, 610, 1000).clicks(900, 0.0, np.random.default_rng(0)),
                                       REF_W, REF_D)
        self.assertIsNone(floor.floor_point_from_pixel((FW / 2, 5)))
        self.assertIsNotNone(floor.floor_point_from_pixel((FW / 2, 900)))


class MazeTests(unittest.TestCase):
    def test_every_cell_is_reachable_and_has_an_entrance_and_exit(self):
        for seed in range(5):
            maze = Maze(8, 6, seed=seed)
            seen, todo = {(0, 0)}, [(0, 0)]
            while todo:
                c, r = todo.pop()
                for dc, dr, leave, _ in Maze.STEPS:
                    inside = (c + dc, r + dr) in maze.passages        # the entrance and exit lead off the grid
                    if inside and leave in maze.passages[(c, r)] and (c + dc, r + dr) not in seen:
                        seen.add((c + dc, r + dr))
                        todo.append((c + dc, r + dr))
            self.assertEqual(len(seen), 8 * 6)
            self.assertIn("N", maze.passages[(0, 0)])
            self.assertIn("S", maze.passages[(7, 5)])


class CameraTests(unittest.TestCase):
    class Stub(Camera):
        def get_frame(self):
            return None

    class MovableStub(Stub, Head):
        def set_pitch(self, duration=None):
            pass

        def tilt(self, direction):
            pass

    def test_base_classes_cannot_be_used_directly(self):
        with self.assertRaises(TypeError):
            Camera()
        with self.assertRaises(TypeError):
            Head()

    def test_only_a_camera_that_is_a_head_has_one(self):
        self.assertIsNone(self.Stub().head)
        movable = self.MovableStub()
        self.assertIs(movable.head, movable)

    def test_iphone_is_a_webcam_found_on_the_cable(self):
        phone = IPhoneCamera(usb_names=["Hub", "Sam's iPhone"],
                             camera_names=["FaceTime HD Camera", "Sam's iPhone Camera"])
        self.assertIsInstance(phone, WebcamSource)
        self.assertIsInstance(phone, Camera)
        self.assertEqual((phone.source, phone.name), (1, "Sam's iPhone Camera"))
        self.assertIsNone(phone.head)

    def test_cameras_are_numbered_by_unique_id_like_opencv(self):
        listed = [{"_name": "FaceTime HD Camera", "spcamera_unique-id": "EAB7A68F-EC2B"},
                  {"_name": "Sam's iPhone Camera", "spcamera_unique-id": "4D125DD6-B548"}]
        self.assertEqual(IPhoneCamera.opencv_order(listed),
                         ["Sam's iPhone Camera", "FaceTime HD Camera"])

    def test_iphone_explains_what_to_fix(self):
        with self.assertRaisesRegex(SystemExit, "No iPhone found on USB"):
            IPhoneCamera(usb_names=["Hub"], camera_names=["FaceTime HD Camera"])
        with self.assertRaisesRegex(SystemExit, "not showing up as a camera"):
            IPhoneCamera(usb_names=["iPhone"], camera_names=["FaceTime HD Camera"])

    def test_webcam_opens_reads_and_releases(self):
        cap = mock.Mock()
        cap.isOpened.return_value = True
        cap.read.return_value = (True, np.zeros((2, 2, 3), np.uint8))
        with mock.patch("cv2.VideoCapture", return_value=cap) as video_capture:
            with WebcamSource(3) as webcam:
                self.assertEqual(webcam.get_frame().shape, (2, 2, 3))
        video_capture.assert_called_once_with(3)
        cap.release.assert_called_once()

    def test_webcam_that_will_not_open_exits_with_its_index(self):
        cap = mock.Mock()
        cap.isOpened.return_value = False
        with mock.patch("cv2.VideoCapture", return_value=cap):
            with self.assertRaisesRegex(SystemExit, "97"):
                WebcamSource(97).open()

    def test_reachy_is_a_camera_and_a_head_and_is_closed_on_exit(self):
        events = []

        class FakeMini:
            def __init__(self, **kwargs):
                self.media = mock.Mock()
                self.media.get_frame.return_value = "frame"

            def __enter__(self):
                events.append("enter")
                return self

            def __exit__(self, *exc):
                events.append("exit")

            def set_target(self, **kwargs):
                events.append("set_target")

        sdk = types.ModuleType("reachy_mini")
        sdk.ReachyMini = FakeMini
        sdk_utils = types.ModuleType("reachy_mini.utils")
        sdk_utils.create_head_pose = lambda **kwargs: "pose"
        with mock.patch.dict(sys.modules, {"reachy_mini": sdk, "reachy_mini.utils": sdk_utils}):
            from robot import ReachyRobot            # the SDK is only imported here, so no install is needed
            with self.assertRaises(ValueError):
                with ReachyRobot(pitch=26) as robot:
                    self.assertIs(robot.head, robot)
                    self.assertEqual(robot.get_frame(), "frame")
                    robot.tilt(1)
                    self.assertEqual(robot.pitch, 28)
                    robot.pitch = 35
                    robot.tilt(1)
                    self.assertEqual(robot.pitch, 35)    # stays inside the safe range
                    raise ValueError("an error while running still closes the robot")
        self.assertEqual(events[0], "enter")
        self.assertEqual(events[-1], "exit")
        ReachyRobot().close()                           # closing one that was never opened does nothing


class KeyTests(unittest.TestCase):
    """The keys of the AR app, with a stub camera (no window, no hardware)."""

    class Head(Camera, Head):
        def __init__(self):
            self.pitch, self.tilts = 26, []

        def get_frame(self):
            return None

        def set_pitch(self, duration=None):
            pass

        def tilt(self, direction):
            self.tilts.append(direction)
            self.pitch += 2 * direction

    class NoHead(Camera):
        def get_frame(self):
            return None

    RAW = np.zeros((FH, FW, 3), np.uint8)

    def calibrated_app(self, camera):
        app = MazeARApp(camera)
        app.floor = FloorPlane.from_clicks(SimulatedCamera(26, 610, 1000).clicks(900, 0.0, np.random.default_rng(0)),
                                           REF_W, REF_D)
        app.renderer = PerspectiveRenderer(app.floor)
        with mock.patch("builtins.print"):
            app.build_floor_maze(self.RAW.shape)
        return app

    def press(self, app, char):
        with mock.patch("builtins.print") as printed:
            app._handle_key(ord(char), self.RAW)
        return " ".join(str(call.args[0]) for call in printed.call_args_list if call.args)

    def test_w_and_s_tilt_the_head_and_clear_the_calibration(self):
        head = self.Head()
        app = self.calibrated_app(head)
        said = self.press(app, "s")
        self.assertEqual(head.tilts, [1])
        self.assertIn("pitch = 28", said)
        self.assertIsNone(app.floor)                     # the floor moved in the image
        self.press(app, "w")
        self.assertEqual(head.tilts, [1, -1])

    def test_w_and_s_without_a_head_only_explain(self):
        app = self.calibrated_app(self.NoHead())
        self.assertIn("no head to tilt", self.press(app, "w"))
        self.assertIsNotNone(app.floor)                  # nothing moved, so the calibration stays

    def test_plus_and_minus_resize_the_cells_within_limits(self):
        app = self.calibrated_app(self.NoHead())
        self.press(app, "=")
        self.assertEqual(app.cell_in_spheros, 2.75)
        self.press(app, "-")
        self.press(app, "-")
        self.assertEqual(app.cell_in_spheros, 2.25)
        for _ in range(20):
            self.press(app, "-")
        self.assertEqual(app.cell_in_spheros, 1.5)
        self.assertEqual(app.layout.cell_mm, 1.5 * app.cfg.sphero_mm)

    def test_c_recalibrates_and_n_makes_a_new_maze_of_the_same_size(self):
        app = self.calibrated_app(self.NoHead())
        before = (app.layout.cols, app.layout.rows)
        self.press(app, "n")
        self.assertEqual((app.maze.cols, app.maze.rows), before)
        self.press(app, "c")
        self.assertIsNone(app.floor)
        self.assertIsNone(app.layout)

    def test_unused_keys_and_keys_before_calibration_do_nothing(self):
        app = MazeARApp(self.NoHead())
        for char in "=-ncx":
            self.press(app, char)                        # none of these may raise before there is a floor
        self.assertIsNone(app.floor)

    def test_h_toggles_the_horizon_overlay(self):
        app = MazeARApp(self.NoHead())
        self.press(app, "h")
        self.assertTrue(app.show_horizon)
        self.press(app, "h")
        self.assertFalse(app.show_horizon)


if __name__ == "__main__":
    unittest.main()
