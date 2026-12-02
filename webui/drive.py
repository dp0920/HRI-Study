"""Driving the Sphero with a game controller's left stick.

The page reads the controller and sends the raw stick position about 10 times a second; this
turns it into a Sphero heading and speed (sent with set_heading / set_speed, so the Sphero keeps
rolling until the next command).

Directions are as the camera sees the floor: pushing the stick up drives the Sphero away from the
camera, right drives it right. The Sphero's own heading 0 points wherever it faced when it connected,
so SpheroService.aim measures the difference with the camera and turns every heading by it.
"""
import math

from . import config


def stick_to_drive(x, y, deadzone=config.DRIVE_DEADZONE,
                   min_speed=config.DRIVE_MIN_SPEED, max_speed=config.DRIVE_MAX_SPEED):
    """Stick position -> (heading, speed).

    x, y: as the browser reports the stick, each -1..1, x to the right and y DOWN.
    heading: degrees clockwise from "away from the camera"; None inside the dead zone (keep the
    current heading). speed: 0 inside the dead zone, else min_speed..max_speed with the tilt.
    """
    tilt = min(1.0, math.hypot(x, y))
    if tilt < deadzone:
        return None, 0
    heading = round(math.degrees(math.atan2(x, -y))) % 360
    speed = round(min_speed + (max_speed - min_speed) * (tilt - deadzone) / (1 - deadzone))
    return heading, speed


def heading_vector(heading):
    """Unit vector on the floor (x right, y away from the camera) for a Sphero heading."""
    r = math.radians(heading)
    return math.sin(r), math.cos(r)


def floor_velocity(heading, speed, mm_per_s_per_speed=config.MM_PER_S_PER_SPEED):
    """The commanded velocity on the floor in mm/s, (0, 0) when stopped."""
    if heading is None or speed <= 0:
        return 0.0, 0.0
    ux, uy = heading_vector(heading)
    v = speed * mm_per_s_per_speed
    return ux * v, uy * v
