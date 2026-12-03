"""Unit tests that need no camera, robot or phone. Run from anywhere:

    python src/reachy/test.py            (or: cd src/reachy && python -m unittest)

The floor tests simulate a camera (known height, pitch and focal length) and "click" a rectangle
lying on the floor through it.
"""
import math
import unittest
from unittest import mock

import numpy as np

from camera import Camera, IPhoneCamera, WebcamSource
from floor import FloorPlane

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


class FloorTests(unittest.TestCase):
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

    def test_camera_fit_makes_lines_exactly_level_and_survives_noisy_clicks(self):
        """With the frame size, the floor is a roll-free camera fitted to the clicks: lines across the
        view are level to the pixel."""
        camera = SimulatedCamera(26, 610, 1000)
        for noise in (0.5, 1.0, 2.0, 3.0):
            for degrees in (0, 15):
                for seed in range(4):
                    with self.subTest(noise=noise, sheet_deg=degrees, seed=seed):
                        clicks = camera.clicks(900, noise, np.random.default_rng(seed), sheet_deg=degrees)
                        floor = FloorPlane.from_clicks(clicks, REF_W, REF_D, frame_size=(FW, FH))
                        cx, cy = floor.ref_center_mm
                        x0, y0, w, d = cx - 300, cy + 200, 600, 600     # floor beyond the sheet
                        (nl, nr, fr, fl), _ = floor.project([(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)])
                        self.assertLess(abs(nl[1] - nr[1]), 0.01)
                        self.assertLess(abs(fl[1] - fr[1]), 0.01)
                        self.assertGreater(nr[0], nl[0])
                        self.assertLess(fl[1], nl[1])
                        self.assertGreater(fr[0] - fl[0], 0)              # the far side is not mirrored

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


class CameraTests(unittest.TestCase):
    class Stub(Camera):
        def get_frame(self):
            return None

    def test_base_classes_cannot_be_used_directly(self):
        with self.assertRaises(TypeError):
            Camera()

    def test_iphone_is_a_webcam_found_on_the_cable(self):
        phone = IPhoneCamera(usb_names=["Hub", "Sam's iPhone"],
                             camera_names=["FaceTime HD Camera", "Sam's iPhone Camera"])
        self.assertIsInstance(phone, WebcamSource)
        self.assertIsInstance(phone, Camera)
        self.assertEqual((phone.source, phone.name), (1, "Sam's iPhone Camera"))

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


if __name__ == "__main__":
    unittest.main()
