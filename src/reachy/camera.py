"""Cameras for the web UI: the Camera base class, webcam and iPhone cameras, and the Reachy's exposure setup."""
import json
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path

import cv2


class CameraExposure:
    """Turns on the camera's auto-exposure priority using `uvc-util` (see README)."""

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
