"""The Sphero BOLT: connect (with retries), read the battery, set the LED, roll, drive."""
import time

from spherov2 import scanner
from spherov2.commands.power import Power
from spherov2.sphero_edu import SpheroEduAPI
from spherov2.utils import ToyUtil


class SpheroBolt:
    TOY_NAME = "SB-C4A8"
    CONNECT_ATTEMPTS = 4

    def __init__(self, toy_name=None, attempts=None):
        self.toy_name = toy_name or self.TOY_NAME
        self.attempts = attempts or self.CONNECT_ATTEMPTS
        self._droid = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *exc):
        self.disconnect()

    def connect(self):
        """Scan + connect, retrying on flaky BLE service discovery
        (e.g. BleakCharacteristicNotFoundError right after connecting)."""
        for attempt in range(1, self.attempts + 1):
            toy = scanner.find_toy(toy_name=self.toy_name)
            print(f"attempt {attempt}/{self.attempts}: found {toy}")
            api = SpheroEduAPI(toy)
            try:
                self._droid = api.__enter__()
                return self
            except Exception as e:
                print("  connect failed:", repr(e))
                try:
                    toy.__exit__(None, None, None)   # drop the half-open connection
                except Exception:
                    pass
                time.sleep(3)
        raise SystemExit("Could not connect. Put the sphero on its charger to reset it, "
                         "toggle Mac Bluetooth off/on, wake the sphero, and try again.")

    def disconnect(self):
        if self._droid is not None:
            self._droid.__exit__(None, None, None)
            self._droid = None

    def report_battery(self):
        toy = self._droid._SpheroEduAPI__toy              # the underlying toy, for the battery query
        try:
            print("battery:", Power.get_battery_percentage(toy), "%",
                  "| voltage:", Power.get_battery_voltage(toy), "V",
                  "| state:", Power.get_battery_state(toy).name,
                  "| voltage state:", Power.get_battery_voltage_state(toy).name)
        except Exception as e:
            print("couldn't read battery:", repr(e))

    def battery_percentage(self):
        """Battery level in percent, or None if the sphero didn't answer."""
        try:
            return Power.get_battery_percentage(self._droid._SpheroEduAPI__toy)
        except Exception:
            return None

    def set_led(self, color):
        """Light the whole 8x8 LED matrix, by sending the BOLT's fill command directly. The library's own
        set_main_led does nothing visible on a BOLT, and its set_matrix_fill refuses ("not supported",
        a wrong check in this Python version) even though the BOLT has the command."""
        toy = self._droid._SpheroEduAPI__toy              # the underlying toy, as for the battery
        toy.draw_compressed_frame_player_fill(0, 0, 7, 7, color.r, color.g, color.b)

    def roll(self, heading, speed, duration):
        self._droid.roll(heading, speed, duration)

    def drive(self, heading, speed):
        """Keep rolling at this heading and speed until the next call (for the game controller).
        heading None keeps the current heading; speed 0 stops.
        One Bluetooth message per call: set_heading and set_speed would each send a roll command and wait
        for its answer, which doubled the delay before the Sphero reacted (and so how far it overshot)."""
        api = self._droid
        if heading is not None:
            api._SpheroEduAPI__heading = int(heading) % 360
        speed = max(-255, min(255, int(speed)))
        api._SpheroEduAPI__speed = speed
        toy = api._SpheroEduAPI__toy
        if speed == 0:
            ToyUtil.roll_stop(toy, api._SpheroEduAPI__heading, False)    # the Sphero's own stop: it brakes
        else:
            ToyUtil.roll_start(toy, api._SpheroEduAPI__heading, speed)
