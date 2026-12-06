"""Turns the controller's left stick into a Sphero heading and speed. Up drives away from the camera."""
import math

from . import config


def stick_to_drive(x, y, deadzone=config.DRIVE_DEADZONE,
                   min_speed=config.DRIVE_MIN_SPEED, max_speed=config.DRIVE_MAX_SPEED):
    """Stick (x right, y down, each -1..1) -> (heading, speed). Inside the dead zone: (None, 0)."""
    tilt = min(1.0, math.hypot(x, y))
    if tilt < deadzone:
        return None, 0
    heading = round(math.degrees(math.atan2(x, -y))) % 360
    speed = round(min_speed + (max_speed - min_speed) * (tilt - deadzone) / (1 - deadzone))
    return heading, speed

