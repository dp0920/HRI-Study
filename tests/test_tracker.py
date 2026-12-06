import cv2
import numpy as np
import pytest

from webui.backends import FakeFrameSource
from webui.tracker import SpheroTracker, find_led


def carpet(w=1920, h=1080):
    """Grey, noisy, like a carpet (and nothing saturated in it)."""
    noise = np.random.default_rng(1).normal(120, 35, (h, w, 1)).clip(0, 255).astype(np.uint8)
    return np.repeat(noise, 3, axis=2)


def led(frame, x, y, r=14, core_white=True, bgr=(0, 0, 255)):
    """A glowing red ball: a red disc with a blown-out white center, like the camera sees it."""
    cv2.circle(frame, (x, y), r, bgr, -1, cv2.LINE_AA)
    if core_white:
        cv2.circle(frame, (x, y), r // 2, (255, 255, 255), -1, cv2.LINE_AA)


@pytest.mark.parametrize("hue", [2, 176])            # red sits on both sides of hue 0
def test_finds_red_on_either_side_of_hue_zero(hue):
    frame = carpet()
    red = cv2.cvtColor(np.uint8([[[hue, 200, 230]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    cv2.circle(frame, (660, 390), 20, red, -1, cv2.LINE_AA)
    x, y, r = find_led(frame)
    assert abs(x - 660) < 3 and abs(y - 390) < 3 and r > 5


def test_finds_the_light_on_carpet_even_with_a_white_core():
    for core in (False, True):
        frame = carpet()
        led(frame, 748, 367, core_white=core)
        x, y, _ = find_led(frame)
        assert abs(x - 748) < 3 and abs(y - 367) < 3


def test_ignores_other_colours():
    frame = carpet()
    led(frame, 500, 500, bgr=(255, 0, 255))          # magenta
    led(frame, 900, 500, bgr=(255, 0, 0))            # blue
    assert find_led(frame) is None


def test_no_light_means_no_detection():
    assert find_led(carpet()) is None


def test_with_two_lights_the_one_near_the_last_position_wins():
    frame = carpet()
    led(frame, 400, 400, r=20)
    led(frame, 1400, 800, r=12)
    assert find_led(frame)[0] == pytest.approx(400, abs=3)                 # biggest, with no history
    x, y, _ = find_led(frame, near=(1390, 790))
    assert abs(x - 1400) < 3 and abs(y - 800) < 3


def test_the_tracker_finds_the_fake_sphero():
    frames = FakeFrameSource(1920, 1080)
    fix = SpheroTracker(frames).locate()
    cx, cy = frames.sphero_center()
    assert abs(fix["px"][0] - cx) < 3 and abs(fix["px"][1] - cy) < 3
