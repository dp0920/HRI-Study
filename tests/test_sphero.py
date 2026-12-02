import pytest

from webui.log import LogBus
from webui.sphero import SpheroService


class FakeBolt:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []

    def connect(self):
        if self.fail:
            raise SystemExit("Could not connect.")
        self.calls.append("connect")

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
    changes = []
    s = SpheroService(LogBus(), factory=factory, on_change=lambda: changes.append(s.status))
    return s, made, changes


def test_connect_uses_the_typed_name_and_reads_the_battery():
    s, made, changes = service()
    s.connect(" sb-69f1 ")
    s.wait_idle()
    assert made[0].name == "SB-69F1"
    assert s.to_dict() == {"name": "SB-69F1", "status": "connected", "battery": 87, "aim_offset": 0}
    assert changes == ["connecting", "connected"]


def test_failed_connect_is_reported_not_fatal():
    s, _, _ = service(fail=True)
    s.connect("SB-69F1")
    s.wait_idle()
    assert s.status == "error" and s.bolt is None
    assert s.log.history[-1]["level"] == "error" and "Could not connect" in s.log.history[-1]["text"]


def test_test_roll_goes_forward_then_back():
    s, made, changes = service()
    s.test_roll()
    s.wait_idle()
    assert "Connect the Sphero first" in s.log.history[-1]["text"]
    s.connect("SB-69F1")
    s.test_roll()
    s.wait_idle()
    assert [c for c in made[0].calls if c[0] == "roll"] == [("roll", 0, 100), ("roll", 180, 100)]
    assert changes[-2:] == ["rolling", "connected"]


def test_disconnect():
    s, made, _ = service()
    s.connect("SB-69F1")
    s.disconnect()
    s.wait_idle()
    assert made[0].calls[-1] == "disconnect" and s.to_dict()["status"] == "disconnected"
    assert s.battery is None


def test_close_stops_and_disconnects_before_exit():
    s, made, _ = service()
    s.connect("SB-69F1")
    s.close()
    assert made[0].calls[-2:] == [("drive", None, 0), "disconnect"]
    assert s.bolt is None and s.status == "disconnected"


def test_close_without_a_connection_is_harmless():
    s, made, _ = service()
    s.close()
    assert made == [] and s.status == "disconnected"


def test_connecting_lights_the_sphero_in_the_tracking_colour():
    s, made, _ = service()
    s.connect("SB-69F1")
    s.wait_idle()
    assert "led" in made[0].calls and s.status == "connected"


def test_the_bolts_light_is_the_whole_led_matrix():
    """The library's set_main_led does nothing visible on a BOLT and set_matrix_fill refuses, so the
    tracking colour is sent as the BOLT's own fill command, over the whole 8x8 matrix."""
    from bolt import SpheroBolt                      # src/sphero/bolt.py
    from spherov2.types import Color

    class Toy:
        def __init__(self):
            self.calls = []

        def draw_compressed_frame_player_fill(self, *args):
            self.calls.append(args)

    class Droid:
        _SpheroEduAPI__toy = Toy()

    bolt = SpheroBolt()
    bolt._droid = Droid()
    bolt.set_led(Color(255, 0, 255))
    assert bolt._droid._SpheroEduAPI__toy.calls == [(0, 0, 7, 7, 255, 0, 255)]


def aiming(forward_deg, moves=True):
    """A connected service whose fake BOLT 'rolls' toward forward_deg (clockwise from away-from-the-camera) on
    roll(0, ...), and a camera that reports where it is."""
    import math
    s, made, _ = service()
    s.sleep = lambda seconds: None
    s.connect()
    s.wait_idle()
    where = [0.0, 0.0]
    real_roll = made[0].roll

    def roll(heading, speed, seconds):
        real_roll(heading, speed, seconds)
        if moves:
            r = math.radians(forward_deg)
            where[0] += 100 * math.sin(r)
            where[1] += 100 * math.cos(r)
    made[0].roll = roll
    return s, made[0], lambda: tuple(where)


@pytest.mark.parametrize("forward", [0, 25, -40, 170])
def test_aiming_finds_the_spheros_own_forward_and_turns_every_heading_by_it(forward):
    s, bolt, locate = aiming(forward)
    s.aim(locate)
    s.wait_idle()
    assert s.aim_offset == round(-forward) % 360 and s.status == "connected"
    assert s.to_dict()["aim_offset"] == s.aim_offset
    s.drive(90, 60)                                        # the stick says right: the camera's right
    s.wait_idle()
    assert ("drive", (90 - forward) % 360, 60) in bolt.calls
    s.drive(None, 0)                                       # a stop has no heading to turn
    s.wait_idle()
    assert ("drive", None, 0) in bolt.calls


def test_the_pages_stick_cannot_cancel_the_aim_roll():
    """The page sends the stick 10 times a second, a centred one too. A stick message that arrives mid-roll
    waits for the roll to finish (one worker does everything in turn), so it can't stop the roll early."""
    s, bolt, locate = aiming(30)
    real_roll = bolt.roll

    def roll(heading, speed, seconds):
        s.drive(None, 0)                                   # the page's next stick message arrives mid-roll
        real_roll(heading, speed, seconds)
    bolt.roll = roll
    s.aim(locate)
    s.wait_idle()
    assert s.aim_offset == 330                             # the roll completed and was measured
    assert bolt.calls.index(("roll", 0, 55)) < bolt.calls.index(("drive", None, 0))


def test_aiming_that_sees_no_movement_changes_nothing():
    s, bolt, locate = aiming(30, moves=False)
    s.aim_offset = 15
    s.aim(locate)
    s.wait_idle()
    assert s.aim_offset == 15 and s.status == "connected"
    assert "not aimed" in s.log.history[-1]["text"]


def test_aiming_needs_a_connected_sphero_the_camera_can_see():
    s, made, _ = service()
    s.aim(lambda: (0, 0))
    s.wait_idle()
    assert "Connect the Sphero" in s.log.history[-1]["text"]
    s.connect()
    s.wait_idle()
    s.aim(lambda: None)
    s.wait_idle()
    assert "can't see the Sphero" in s.log.history[-1]["text"]
    assert not any(c[0] == "roll" for c in made[0].calls if isinstance(c, tuple))


def test_a_new_connection_forgets_the_aim():
    s, made, _ = service()
    s.connect()
    s.wait_idle()
    s.aim_offset = 320
    s.disconnect()
    s.wait_idle()
    assert s.aim_offset == 0
