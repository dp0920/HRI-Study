import math
import threading

from webui.log import LogBus
from webui.sphero import SpheroService


class FakeBolt:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []

    def connect(self):
        if self.fail:
            raise SystemExit("Could not connect.")

    def disconnect(self):
        self.calls.append("disconnect")

    def battery_percentage(self):
        return 87

    def set_led(self, color):
        self.calls.append("led")

    def roll(self, heading, speed, seconds):
        self.calls.append(("roll", heading, speed))

    def drive(self, heading, speed):
        self.calls.append(("drive", heading, speed))


def service(fail=False):
    made = []

    def factory(name):
        made.append(FakeBolt(name, fail))
        return made[-1]
    s = SpheroService(LogBus(), factory=factory, sleep=lambda seconds: None)
    return s, made


def test_connect_reads_the_battery_and_lights_up():
    s, made = service()
    s.connect(" sb-69f1 ")
    s.wait_idle()
    assert s.to_dict() == {"name": "SB-69F1", "status": "connected", "battery": 87, "aim_offset": 0}
    assert "led" in made[0].calls


def test_a_failed_connect_is_reported():
    s, _ = service(fail=True)
    s.connect("SB-69F1")
    s.wait_idle()
    assert s.status == "error" and "Could not connect" in s.log.history[-1]["text"]


def test_close_stops_and_disconnects():
    s, made = service()
    s.connect("SB-69F1")
    s.close()
    assert made[0].calls[-2:] == [("drive", None, 0), "disconnect"] and s.status == "disconnected"


def test_only_the_newest_stick_command_is_sent():
    s, made = service()
    s.connect("SB-69F1")
    s.wait_idle()
    gate = threading.Event()
    s._jobs.put(gate.wait)                       # a slow Bluetooth call is in progress
    s.drive(0, 60)
    s.drive(90, 70)
    gate.set()
    s.wait_idle()
    assert [c for c in made[0].calls if c[0] == "drive"] == [("drive", 90, 70)]


def test_aiming_measures_which_way_it_rolls_and_turns_headings_to_match():
    s, made = service()
    s.connect("SB-69F1")
    s.wait_idle()
    where = [500.0, 500.0]
    real_roll = made[0].roll

    def roll(heading, speed, seconds):         # its own forward is 30° right of up the screen
        real_roll(heading, speed, seconds)
        where[0] += 100 * math.sin(math.radians(30))
        where[1] -= 100 * math.cos(math.radians(30))
    made[0].roll = roll
    s.aim(lambda: tuple(where))
    s.wait_idle()
    assert s.aim_offset == 330
    s.drive(0, 50)                              # up on the stick
    s.wait_idle()
    assert ("drive", 330, 50) in made[0].calls
