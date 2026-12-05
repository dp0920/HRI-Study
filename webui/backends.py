import threading
import time
import urllib.request

import cv2
import numpy as np

from . import config


# fakes, for running with no hardware

class FakeHeadDriver:
    def __init__(self, pitch=0.0):
        self.pitch = pitch
        self.calls = []  # for tests

    def set_pitch(self, degrees):
        self.calls.append(degrees)
        self.pitch = degrees

    def get_pitch(self):
        return self.pitch


class FakeFrameSource:
    """A grey floor with a 123 mm square to calibrate on and a Sphero at the maze entrancex."""

    # the square's corners as fractions of the frame: near-left, near-right, far-right, far-left
    RECT = ((0.471739, 0.602849), (0.528261, 0.602849), (0.52575, 0.553574), (0.47425, 0.553574))
    SPHERO = (0.367280, 0.285920)         # the maze's entrance cell

    def __init__(self, width=1920, height=1080, head=None):
        self.w, self.h, self.head = width, height, head
        noise = np.random.default_rng(0).normal(200, 6, (height, width, 1))
        self.table = np.repeat(noise.clip(0, 255).astype(np.uint8), 3, axis=2)
        self._draw_marker()
        self.count = 0

    def _draw_marker(self):
        """Make a real ArUco marker onto the square, with its top edge away from the camera."""
        from . import marker
        px = 240
        img = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(marker.DICTIONARY), marker.MARKER_ID, px)
        near_l, near_r, far_r, far_l = self.rect_corners()
        H = cv2.getPerspectiveTransform(np.float32([[0, 0], [px, 0], [px, px], [0, px]]),
                                        np.float32([far_l, far_r, near_r, near_l]))
        warped = cv2.warpPerspective(img, H, (self.w, self.h), borderValue=255)
        inside = cv2.warpPerspective(np.full((px, px), 255, np.uint8), H, (self.w, self.h)) > 0
        self.table[inside] = warped[inside][:, None]

    def rect_corners(self):
        """The square's corners in frame pixels."""
        return [(x * self.w, y * self.h) for x, y in self.RECT]

    def sphero_center(self):
        """The fake Sphero's center in frame pixels."""
        shift = int((self.head.get_pitch() - config.PITCH) * 12) if self.head else 0
        return int(self.w * self.SPHERO[0]), int(self.h * self.SPHERO[1]) - shift

    def size(self):
        return self.w, self.h

    def get_frame(self):
        self.count += 1
        frame = self.table.copy()
        cv2.circle(frame, self.sphero_center(), self.h // 36, (70, 70, 75), -1, cv2.LINE_AA)
        cv2.circle(frame, self.sphero_center(), self.h // 90, (255, 0, 255), -1, cv2.LINE_AA)   # its light
        cv2.putText(frame, f"FAKE frame {self.count}", (20, self.h - 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (90, 90, 90), 2)
        return frame


def make_fake_backends(width=1920, height=1080):
    head = FakeHeadDriver(config.PITCH)
    return FakeFrameSource(width, height, head), head


# an iPhone or any webcam

class CameraFrameSource:
    def __init__(self, camera, first_frame_timeout=5.0):
        self.camera = camera
        self.camera.open()
        self.last = None
        self._lock = threading.Lock()
        deadline = time.monotonic() + first_frame_timeout
        while self.last is None:
            self._read()
            if self.last is None:
                if time.monotonic() > deadline:
                    self.camera.close()
                    raise SystemExit("The camera opened but sent no picture. Try again.")
                time.sleep(0.05)
        threading.Thread(target=self._loop, daemon=True).start()

    def _read(self):
        frame = self.camera.get_frame()
        if frame is not None:
            with self._lock:
                self.last = frame

    def _loop(self):
        while True:
            self._read()
            time.sleep(0.005)

    def size(self):
        return self.last.shape[1], self.last.shape[0]

    def get_frame(self):
        with self._lock:
            return self.last


def make_camera_backends(name):
    from camera import IPhoneCamera, WebcamSource   # src/reachy/camera.py
    if name == "iphone":
        camera = IPhoneCamera()
        print(f"Using {camera.name} (camera index {camera.source})", flush=True)
    else:
        camera = WebcamSource(int(name))
    return CameraFrameSource(camera), None


# real Reachy Mini

def daemon_running():
    try:
        return b"running" in urllib.request.urlopen(config.DAEMON_STATUS_URL, timeout=2).read()
    except Exception:
        return False


class ReachyFrameSource:
    def __init__(self, mini):
        self.mini = mini
        self.last = None
        self.focal_px = None
        self._maps = None
        for _ in range(50):  # wait up to 2.5 s for the first frame
            if self.get_frame() is not None:
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("no frame from the Reachy camera")
        self._set_up_undistortion()

    def _set_up_undistortion(self):
        try:
            camera = self.mini.media.camera
            K, D, (cw, ch) = camera.K, camera.D, camera.resolution
        except Exception as exc:
            print(f"warning: no Reachy camera calibration ({exc}); the maze perspective is guessed", flush=True)
            return
        if K is None or D is None:
            print("warning: no Reachy camera calibration; the maze perspective is guessed", flush=True)
            return
        h, w = self.last.shape[:2]
        K = np.array(K, np.float64) * [[w / cw], [h / ch], [1.0]]     # in case frames differ in size
        f = float(K[0, 0])
        K[1, 1] = f
        new_K = np.array([[f, 0.0, w / 2], [0.0, f, h / 2], [0.0, 0.0, 1.0]])
        self._maps = cv2.initUndistortRectifyMap(K, np.array(D, np.float64), None, new_K, (w, h), cv2.CV_16SC2)
        self.focal_px = f
        self.last = self._undistort(self.last)
        print(f"Reachy camera: lens distortion corrected, focal length {f:.0f} px", flush=True)

    def _undistort(self, frame):
        return frame if self._maps is None else cv2.remap(frame, *self._maps, cv2.INTER_LINEAR)

    def size(self):
        return self.last.shape[1], self.last.shape[0]

    def get_frame(self):
        frame = self.mini.media.get_frame()
        if frame is not None:
            self.last = self._undistort(frame)
        return self.last


class ReachyHeadDriver:
    def __init__(self, mini):
        self.mini = mini
        self.pitch = 0.0

    def set_pitch(self, degrees):
        from reachy_mini.utils import create_head_pose
        pose = create_head_pose(x=config.HEAD_X_MM, pitch=degrees, mm=True, degrees=True)
        self.mini.goto_target(head=pose, duration=0.3)
        self.pitch = degrees

    def get_pitch(self):
        return self.pitch


def warning_beeps(rate):
    """The audio warning: BEEP_COUNT square-wave beeps, like a car reversing, as float32 samples."""
    n, fade = int(rate * config.BEEP_MS / 1000), int(rate * 0.01)
    t = np.arange(n) / rate
    envelope = np.minimum(1.0, np.minimum(np.arange(n), np.arange(n)[::-1]) / fade)       # no clicks
    beep = np.where(np.sin(2 * np.pi * config.BEEP_HZ * t) >= 0, 1.0, -1.0) * envelope * config.BEEP_VOLUME
    gap = np.zeros(int(rate * config.BEEP_GAP_MS / 1000))
    return np.concatenate(([beep, gap] * config.BEEP_COUNT)[:-1]).astype(np.float32)


class ReachySpeaker:
    """Plays the audio warning on the Reachy Mini's speaker, as its SDK docs describe: start_playing() once,
    then push_audio_sample() with float32 samples at the output rate, which returns at once."""

    def __init__(self, mini):
        self.media = mini.media
        self.media.start_playing()
        self.samples = warning_beeps(self.media.get_output_audio_samplerate())

    def play(self):
        self.media.push_audio_sample(self.samples)

    def close(self):
        self.media.stop_playing()


def make_speaker(head):
    """The Reachy's speaker, or None (any other backend, or no audio): the page then plays the warning."""
    mini = getattr(head, "mini", None)
    if mini is None or getattr(mini.media, "audio", None) is None:
        return None
    try:
        return ReachySpeaker(mini)
    except Exception as exc:
        print(f"warning: the Reachy's speaker isn't available ({exc}); the laptop will play the audio warning", flush=True)
        return None


def make_reachy_backends():
    from reachy_mini import ReachyMini
    from camera import CameraExposure   # src/reachy/camera.py
    try:
        CameraExposure().enable()
    except Exception as exc:
        print(f"warning: camera exposure helper failed ({exc}); the image may be darker", flush=True)
    mini = ReachyMini()
    time.sleep(1.0)
    return ReachyFrameSource(mini), ReachyHeadDriver(mini)
