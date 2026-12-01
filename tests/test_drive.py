import threading

import pytest

from webui import config
from webui.drive import floor_velocity, stick_to_drive

from test_sphero import service


def test_dead_zone_stops_and_keeps_the_heading():
    assert stick_to_drive(0.05, -0.05) == (None, 0)


@pytest.mark.parametrize("x, y, heading", [(0, -1, 0), (1, 0, 90), (0, 1, 180), (-1, 0, 270),
                                           (-0.7, 0.7, 225)])
def test_the_stick_direction_is_the_direction_on_screen(x, y, heading):
    # the browser reports y DOWN; heading 0 = away from the camera = up on the screen
    assert stick_to_drive(x, y)[0] == heading


def test_speed_grows_with_the_tilt():
    assert stick_to_drive(0, -config.DRIVE_DEADZONE)[1] == config.DRIVE_MIN_SPEED
    assert stick_to_drive(0, -1)[1] == config.DRIVE_MAX_SPEED
    assert stick_to_drive(0.9, -0.9)[1] == config.DRIVE_MAX_SPEED   # a diagonal past the rim is full tilt
    half = stick_to_drive(0, -0.6)[1]
    assert config.DRIVE_MIN_SPEED < half < config.DRIVE_MAX_SPEED


def test_floor_velocity():
    vx, vy = floor_velocity(90, 100, mm_per_s_per_speed=5)
    assert vx == pytest.approx(500) and vy == pytest.approx(0, abs=1e-9)
    assert floor_velocity(None, 0) == (0.0, 0.0)
    assert floor_velocity(45, 0) == (0.0, 0.0)


def test_only_the_newest_stick_command_is_sent():
    s, made, _ = service()
    s.drive(0, 60)                               # not connected yet: dropped
    s.connect("SB-69F1")
    s.wait_idle()
    gate = threading.Event()
    s._jobs.put(gate.wait)                       # a slow Bluetooth call is in progress...
    s.drive(0, 60)
    s.drive(90, 70)
    s.drive(180, 80)                             # ...and three stick updates arrive meanwhile
    gate.set()
    s.wait_idle()
    s.drive(180, 80)                             # unchanged: nothing to send
    s.wait_idle()
    assert [c for c in made[0].calls if c[0] == "drive"] == [("drive", 180, 80)]
