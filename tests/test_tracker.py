import cv2
import numpy as np
import pytest

from webui import config
from webui.backends import FakeFrameSource, FakeHeadDriver
from webui.log import LogBus
from webui.state import AppState
from webui.tracker import SpheroTracker, find_led


def carpet(w=1920, h=1080):
    """Grey, noisy, like a carpet (and nothing saturated in it)."""
    noise = np.random.default_rng(1).normal(120, 35, (h, w, 1)).clip(0, 255).astype(np.uint8)
    return np.repeat(noise, 3, axis=2)


def led(frame, x, y, r=14, core_white=True):
    """A glowing magenta ball: a magenta disc with a blown-out white centre, like the camera sees it."""
    cv2.circle(frame, (x, y), r, (255, 0, 255), -1, cv2.LINE_AA)
    if core_white:
        cv2.circle(frame, (x, y), r // 2, (255, 255, 255), -1, cv2.LINE_AA)


def test_finds_the_violet_light_the_real_camera_shows():
    """A frame measured on the real setup: the LED reads hue 127, saturation ~95, value ~195."""
    frame = carpet()
    violet = cv2.cvtColor(np.uint8([[[127, 95, 195]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    cv2.circle(frame, (660, 390), 20, violet, -1, cv2.LINE_AA)
    x, y = find_led(frame)
    assert abs(x - 660) < 3 and abs(y - 390) < 3


def test_finds_the_light_on_carpet_even_with_a_white_core():
    for core in (False, True):
        frame = carpet()
        led(frame, 748, 367, core_white=core)
        x, y = find_led(frame)
        assert abs(x - 748) < 3 and abs(y - 367) < 3


def test_no_light_means_no_detection():
    assert find_led(carpet()) is None


def test_with_two_lights_the_one_near_the_last_position_wins():
    frame = carpet()
    led(frame, 400, 400, r=20)
    led(frame, 1400, 800, r=12)
    assert find_led(frame)[0] == pytest.approx(400, abs=3)                 # biggest, with no history
    x, y = find_led(frame, near=(1390, 790))
    assert abs(x - 1400) < 3 and abs(y - 800) < 3


def test_the_tracker_puts_the_sphero_where_it_was_clicked():
    """The fake lit Sphero stands on the entrance of the first bank maze, so the tracker puts it there."""
    frames = FakeFrameSource(1920, 1080, head=None)
    state = AppState(frames.size(), FakeHeadDriver(), LogBus(), pitch=26)
    state.start()
    state.handle_command("next")
    for x, y in frames.rect_corners():
        state.handle_click(x, y)
    tracker = SpheroTracker(frames)
    fix = tracker.locate(state.floor, state.layout)
    assert fix is not None
    lay = state.layout
    entrance = (lay.origin[0] + (lay.entrance_col + 0.5) * lay.cell_mm,
                lay.origin[1] + lay.rows * lay.cell_mm - lay.cell_mm / 2)
    assert fix["mm"] == pytest.approx(list(entrance), abs=25)      # a pixel is ~17 mm at the far end
    assert abs(fix["px"][0] - frames.sphero_center()[0]) < 3
    tracker.forget()
    assert tracker.px is None and tracker.mm is None
