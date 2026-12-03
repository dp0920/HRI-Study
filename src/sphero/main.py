"""Sphero BOLT diagnostic: report battery, then try rolling at increasing speeds.

Run:  python src/sphero/main.py
      Add --name SB-XXXX for a BOLT other than the default (the code printed on the sphero).
Put the sphero on a smooth, hard surface with a clear path. Each speed has its own color
(magenta 60, blue 100, cyan 140, yellow 180, red 220); white means paused. Note the first
color at which it moves.
"""
import argparse
import time

from spherov2.types import Color

from bolt import SpheroBolt


class SpheroDiagnostic:
    # speed -> (color name, color shown while rolling at that speed)
    SPEED_COLORS = {
        60:  ("magenta", Color(255, 0, 255)),
        100: ("blue",    Color(0, 0, 255)),
        140: ("cyan",    Color(0, 255, 255)),
        180: ("yellow",  Color(255, 255, 0)),
        220: ("red",     Color(255, 0, 0)),
    }
    IDLE_COLOR = Color(255, 255, 255)             # white = paused / ready
    DURATION = 1.0

    def __init__(self, bolt):
        self.bolt = bolt

    def run(self):
        self.bolt.report_battery()
        self.bolt.set_led(self.IDLE_COLOR)
        time.sleep(0.5)
        for speed, (name, color) in self.SPEED_COLORS.items():
            print(f"rolling at speed {speed} ({name}) for {self.DURATION}s ...")
            self.bolt.set_led(color)
            self.bolt.roll(0, speed, self.DURATION)
            self.bolt.set_led(self.IDLE_COLOR)
            time.sleep(1.5)                       # pause so you can see whether it moved
        print("done")


def main():
    parser = argparse.ArgumentParser(description="Sphero BOLT speed diagnostic.")
    parser.add_argument("--name", default=SpheroBolt.TOY_NAME,
                        help=f"the BOLT's Bluetooth name (default {SpheroBolt.TOY_NAME})")
    args = parser.parse_args()
    with SpheroBolt(toy_name=args.name) as bolt:
        SpheroDiagnostic(bolt).run()


if __name__ == "__main__":
    main()
