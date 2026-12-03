"""Cameras and camera helpers: the Camera / Head base classes, webcam and iPhone cameras, exposure
setup, frame clean-up, sphero detection, and a plain viewer.

Run this file directly for the plain camera viewer (press q to quit).
"""
import json
import subprocess
import time
from abc import ABC, abstractmethod
from pathlib import Path

import cv2
import numpy as np


class CameraExposure:
    """Turns on the camera's auto-exposure priority using `uvc-util` (see README)."""

    # Expects uvc-util cloned and built in this folder: src/reachy/uvc-util/src/uvc-util
    UVC_UTIL = str(Path(__file__).resolve().parent / "uvc-util" / "src" / "uvc-util")
    CAMERA = "Reachy Mini Camera"

    def enable(self):
        if not Path(self.UVC_UTIL).exists():
            print(f"[warn] uvc-util not found at {self.UVC_UTIL}; skipping auto-exposure setup")
            return
        get = subprocess.run([self.UVC_UTIL, "-N", self.CAMERA, "-o", "auto-exposure-priority"],
                             capture_output=True, text=True)
        if get.returncode == 0 and get.stdout.strip() == "1":
            return  # already on
        res = subprocess.run([self.UVC_UTIL, "-N", self.CAMERA, "-s", "auto-exposure-priority=1"],
                             capture_output=True, text=True)
        if res.returncode != 0:
            print(f"[warn] couldn't set auto-exposure (exit {res.returncode}): "
                  f"{(res.stderr or res.stdout).strip()}")


class Head(ABC):
    """A camera mount the program can tilt (the Reachy's head). Cameras without one have to be
    positioned by hand."""

    pitch = 0                           # degrees; positive looks down

    @abstractmethod
    def set_pitch(self, duration=None):
        """Point the head at self.pitch (smoothly, blocking, if a duration is given)."""

    @abstractmethod
    def tilt(self, direction):
        """Nudge the pitch one step: +1 = down, -1 = up."""


class Camera(ABC):
    """Anything that supplies video frames. Use it as a context manager: the camera is opened on
    entry and released on exit. A camera that can also move itself (the Reachy) is a Head as well."""

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    def open(self):
        """Start the camera. Exits with a message saying what to fix if it cannot start."""

    def close(self):
        """Release the camera."""

    @abstractmethod
    def get_frame(self):
        """Latest BGR frame (a read-only numpy array), or None if there isn't one yet."""

    @property
    def head(self):
        """This camera's Head, or None if it has to be positioned by hand (a phone, a webcam)."""
        return self if isinstance(self, Head) else None


class WebcamSource(Camera):
    """Any webcam OpenCV can read, by index.

    An iPhone shows up as a webcam index through Continuity Camera (macOS 13+, iOS 16+, same
    Apple ID). Needs no Reachy software.
    """

    def __init__(self, source=0):
        self.source = source
        self._cap = None

    def open(self):
        self._cap = cv2.VideoCapture(self.source)
        if not self._cap.isOpened():
            self._cap.release()
            raise SystemExit(f"Could not open camera {self.source!r}. Check the index "
                             f"(try --list-cameras) and that Terminal has camera permission "
                             f"(System Settings > Privacy & Security > Camera).")

    def close(self):
        if self._cap is not None:
            self._cap.release()

    def get_frame(self):
        """Latest camera frame, or None if there isn't one."""
        ok, frame = self._cap.read()
        return frame if ok else None

    @staticmethod
    def list_indices(max_index=5):
        """[(index, (width, height))] for each webcam index that opens."""
        found = []
        for i in range(max_index):
            cap = cv2.VideoCapture(i)
            if cap.isOpened():
                found.append((i, (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                                  int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))))
            cap.release()
        return found


class IPhoneCamera(WebcamSource):
    """An iPhone plugged into this Mac with a USB cable, as a Continuity Camera webcam.

    Like the Reachy, it only counts when it is physically connected: the phone must be listed as a
    USB device AND as a camera. A phone that is only connected wirelessly is rejected. macOS only.
    Creating one does that check (and exits with what to fix if it fails); `name` and `source` say
    which camera was picked.
    """

    NAME_HINT = "iphone"

    def __init__(self, usb_names=None, camera_names=None):
        index, self.name = self.find(usb_names, camera_names)
        super().__init__(index)

    @staticmethod
    def _profiler(data_type):
        out = subprocess.run(["system_profiler", "-json", data_type],
                             capture_output=True, text=True).stdout
        try:
            return json.loads(out).get(data_type, [])
        except ValueError:
            return []

    @classmethod
    def _names(cls, node):
        """Every "_name" in a system_profiler tree (devices nest under "_items")."""
        if isinstance(node, list):
            return [n for child in node for n in cls._names(child)]
        if not isinstance(node, dict):
            return []
        own = [node["_name"]] if "_name" in node else []
        return own + cls._names(node.get("_items", []))

    @classmethod
    def usb_names(cls):
        # newer macOS lists devices under SPUSBHostDataType, older under SPUSBDataType
        return cls._names(cls._profiler("SPUSBDataType")) + cls._names(cls._profiler("SPUSBHostDataType"))

    @classmethod
    def camera_names(cls):
        """Camera names in the order OpenCV numbers them."""
        return cls.opencv_order(cls._profiler("SPCameraDataType"))

    @staticmethod
    def opencv_order(cameras):
        """Names from system_profiler's camera entries, sorted by unique ID: OpenCV's macOS backend
        numbers webcams in that order, not in the order system_profiler lists them (with an iPhone
        and a FaceTime camera the two orders can disagree, and the laptop camera opens instead)."""
        cameras = [c for c in cameras if isinstance(c, dict) and "_name" in c]
        return [c["_name"] for c in sorted(cameras, key=lambda c: c.get("spcamera_unique-id", ""))]

    @classmethod
    def find(cls, usb_names=None, camera_names=None):
        """(webcam index, camera name) of the cable-connected iPhone, or exit with what to fix.

        The index is the iPhone's position in macOS's camera list, which is the order OpenCV
        numbers webcams in. The caller prints it, so a wrong pick is visible."""
        usb = cls.usb_names() if usb_names is None else usb_names
        cams = cls.camera_names() if camera_names is None else camera_names
        if not any(cls.NAME_HINT in n.lower() for n in usb):
            raise SystemExit("No iPhone found on USB. Plug it into this Mac with the cable, unlock it, "
                             "and tap Trust if it asks. (Wireless connections are not accepted.)")
        for index, name in enumerate(cams):
            if cls.NAME_HINT in name.lower():
                return index, name
        raise SystemExit("The iPhone is plugged in but is not showing up as a camera. Unlock it, make sure "
                         "it is signed in to the same Apple ID as this Mac (iOS 16+, macOS 13+), keep the "
                         "rear camera uncovered, and try again.")


class FrameEnhancer:
    """Noise reduction and gamma correction for the camera feed."""

    def __init__(self, gamma=1.5):
        self.lut = np.array([(i / 255.0) ** (1.0 / gamma) * 255 for i in range(256)], dtype=np.uint8)
        self._avg = None

    def enhance(self, frame):
        f = frame.astype(np.float32)
        # Exponential moving average across frames: cuts noise, costs a little motion smear
        self._avg = f if self._avg is None else cv2.addWeighted(self._avg, 0.7, f, 0.3, 0)
        out = cv2.LUT(np.clip(self._avg, 0, 255).astype(np.uint8), self.lut)
        return cv2.bilateralFilter(out, d=5, sigmaColor=40, sigmaSpace=5)


class SpheroDetector:
    """Finds the sphero in a frame. Not used for sizing any more (the maze is sized in mm from the
    floor calibration); kept for the planned sphero tracking."""

    def find(self, frame):
        """Return (x, y, r) of the strongest circle in the plausible size range, or None."""
        # Work on a small copy (Hough on full-res frames is slow), then scale results back up.
        h = frame.shape[0]
        k = 240.0 / h
        small = cv2.resize(frame, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        gray = cv2.medianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), 5)
        c = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1.2, minDist=60,
                             param1=100, param2=30,
                             minRadius=int(0.02 * 240), maxRadius=int(0.12 * 240))
        if c is None:
            return None
        x, y, r = c[0][0]
        return (x / k, y / k, r / k)

    def is_stable(self, dets):
        """True once ~10 recent detections agree on size AND position (filters out stray circles)."""
        if len(dets) < 10:
            return False
        a = np.array(dets)
        r = np.median(a[:, 2])
        return a[:, 2].std() < 0.08 * r and a[:, 0].std() < 0.5 * r and a[:, 1].std() < 0.5 * r


class CameraViewer:
    """Plain live view of any Camera, cleaned up by a FrameEnhancer."""

    def __init__(self, camera, enhancer=None, window="Reachy Mini"):
        self.camera = camera
        self.enhancer = enhancer or FrameEnhancer()
        self.window = window

    def run(self):
        try:
            while True:
                frame = self.camera.get_frame()
                if frame is None:
                    time.sleep(0.01)
                    continue
                cv2.imshow(self.window, self.enhancer.enhance(frame))
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    from robot import ReachyRobot

    with ReachyRobot(media_backend="default") as camera:
        CameraViewer(camera).run()
