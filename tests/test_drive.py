from webui import config
from webui.drive import stick_to_drive


def test_the_dead_zone_stops():
    assert stick_to_drive(0.05, -0.05) == (None, 0)


def test_the_stick_direction_is_the_heading():
    # the browser reports y down; heading 0 is up the screen
    assert [stick_to_drive(x, y)[0] for x, y in [(0, -1), (1, 0), (0, 1), (-1, 0)]] == [0, 90, 180, 270]


def test_speed_grows_with_the_tilt():
    assert stick_to_drive(0, -config.DRIVE_DEADZONE)[1] == config.DRIVE_MIN_SPEED
    assert stick_to_drive(0, -1)[1] == config.DRIVE_MAX_SPEED
