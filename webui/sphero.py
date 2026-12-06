"""The Sphero: connect, test roll, aim and drive. Bluetooth calls run one at a time on a worker thread."""
import math
import queue
import threading
import time

from . import config


def default_factory(name):
    from bolt import SpheroBolt          # src/sphero/bolt.py
    return SpheroBolt(toy_name=name)


class SpheroService:
    def __init__(self, log, name=None, factory=default_factory, on_change=None, sleep=time.sleep):
        self.log = log
        self.name = name                 # the default name in src/sphero/bolt.py
        self.factory = factory
        self.on_change = on_change or (lambda: None)
        self.sleep = sleep
        self.status = "disconnected"     # disconnected, connecting, connected, rolling, error
        self.battery = None
        self.bolt = None
        self._jobs = queue.Queue()
        self._drive_lock = threading.Lock()
        self._drive_target = (None, 0)   # newest (heading, speed)
        self._drive_pending = False
        self._sent = None                # last (heading, speed) the Sphero got
        self.aim_offset = 0              # degrees added to every heading so up is away from the camera
        threading.Thread(target=self._work, daemon=True).start()

    def to_dict(self):
        return {"name": self.name or "", "status": self.status, "battery": self.battery, "aim_offset": self.aim_offset}

    # called from the server-- each queues a job and returns at once
    def connect(self, name=None):
        if name:
            self.name = name.strip().upper()
        self._jobs.put(self._connect)

    def disconnect(self):
        self._jobs.put(self._disconnect)

    def aim(self, locate):
        """Roll forward briefly and measure the direction with the camera."""
        self._jobs.put(lambda: self._aim(locate))

    def drive(self, heading, speed):
        """Queue the newest command, at most one at a time so old ones dont pile up. heading None keeps the current one."""
        with self._drive_lock:
            self._drive_target = (heading, speed)
            if self._drive_pending:
                return
            self._drive_pending = True
        self._jobs.put(self._drive)

    def close(self, timeout=8.0):
        """Stop and disconnect the Sphero."""
        done = threading.Event()

        def job():
            try:
                if self.bolt is not None:
                    self.bolt.drive(None, 0)
            except Exception:
                pass
            self._disconnect()
            done.set()

        self._jobs.put(job)
        if not done.wait(timeout):
            self.log.emit("The Sphero did not disconnect in time", "warn")

    def wait_idle(self):
        """Block until every queued job has run-- for tests."""
        self._jobs.join()

    # worker thread
    def _work(self):
        while True:
            job = self._jobs.get()
            try:
                job()
            except BaseException as exc:  # connect raises SystemExit when it gives up
                self.log.emit(f"Sphero: {exc}", "error")
                self._set("error")
            finally:
                self._jobs.task_done()

    def _set(self, status):
        self.status = status
        self.on_change()

    def _connect(self):
        if self.bolt is not None:
            self.log.emit("Sphero is already connected")
            return
        self._set("connecting")
        self.log.emit(f"Looking for Sphero {self.name or '(default name)'} over Bluetooth…")
        bolt = self.factory(self.name)
        bolt.connect()
        self.bolt = bolt
        self.battery = bolt.battery_percentage()
        self.log.emit(f"Sphero connected (battery {self.battery}%)" if self.battery is not None
                      else "Sphero connected")
        self.light_up()
        self._set("connected")

    def light_up(self):
        """Set the tracking color the camera looks for."""
        try:
            from spherov2.types import Color
            self.bolt.set_led(Color(*config.TRACK_LED_RGB))
        except Exception as exc:
            self.log.emit(f"Couldn't set the Sphero's light, so it can't be tracked: {exc}", "warn")

    def _drive(self):
        with self._drive_lock:
            command, self._drive_pending = self._drive_target, False
        if self.bolt is None or self.status == "rolling" or (command, self.aim_offset) == self._sent:
            return
        heading, speed = command
        self.bolt.drive(None if heading is None else (heading + self.aim_offset) % 360, speed)
        self._sent = (command, self.aim_offset)       # a new aim resends the same command

    def _aim(self, locate):
        start = locate()
        if self.bolt is None:
            self.log.emit("Connect the Sphero first", "warn")
            return
        if start is None:
            self.log.emit("The camera can't see the Sphero's light yet, so it can't tell which way it rolls", "warn")
            return
        self._set("rolling")             # the stick is ignored meanwhile
        self.log.emit("Aiming: the Sphero rolls forward for a moment")
        self.bolt.roll(0, config.AIM_SPEED, config.AIM_SECONDS)
        self.sleep(config.AIM_SETTLE_S)
        end = locate()
        self._sent = None
        moved = None if end is None else (end[0] - start[0], start[1] - end[1])   # screen y points down
        if moved is None or math.hypot(*moved) < config.AIM_MIN_PX:
            self.log.emit("The Sphero barely moved, or the camera lost it: not aimed. "
                          "Is it on a hard floor with room in front of it?", "warn")
        else:
            off = math.degrees(math.atan2(*moved))       # clockwise from away-from-the-camera
            self.aim_offset = round(-off) % 360
            self.log.emit(f"Aimed: its forward was {off:+.0f}° off, now corrected. "
                          "Put it back on the entrance (rolling moved it).")
        self._set("connected")

    def _disconnect(self):
        self._sent = None
        self.aim_offset = 0
        if self.bolt is not None:
            self.bolt.disconnect()
            self.bolt = None
            self.log.emit("Sphero disconnected")
        self.battery = None
        self._set("disconnected")
