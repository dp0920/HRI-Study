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
    assert s.to_dict() == {"name": "SB-69F1", "status": "connected", "battery": 87}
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
