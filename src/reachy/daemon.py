"""The Reachy Mini daemon: start it, wake and park the robot, stop it, and keep a log of what it says.

Use it as a context manager, like the cameras and the Sphero: entering starts the daemon (or uses one that
is already running) and wakes the robot; leaving puts the robot to sleep and stops the daemon.

    with ReachyDaemon():
        ...                      # connect a ReachyMini, run the study

The daemon is started with ./start_daemon.sh (never reachy-mini-daemon itself: see that script for why).
Its output goes to logs/<date>_<time>-daemon.log, one file per run, every line stamped with the local time in
the same format as the `wall_time` column of the participants' logs/<participant>.csv, so a problem with the
Reachy can be lined up with the trial it happened in. A daemon that was already running is used and stopped
at the end like one we started, but its output is not captured: it goes wherever that daemon was started.
"""
import json
import os
import signal
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ReachyDaemon:
    URL = "http://localhost:8000"
    PORT = 8000
    SCRIPT = ROOT / "start_daemon.sh"
    LOG_DIR = ROOT / "logs"

    def __init__(self, script=SCRIPT, log_dir=LOG_DIR, timeout=90.0, stop_wait=15.0, say=print, sleep=time.sleep):
        self.script = Path(script)
        self.log_dir = Path(log_dir)
        self.timeout = timeout          # seconds to wait for a daemon we start to come up
        self.stop_wait = stop_wait      # seconds it gets to stop on Ctrl+C before it is told firmly
        self.say = say                  # called with a message to show the person running this
        self.sleep = sleep
        self.log_path = None            # this run's log file, once we have started a daemon
        self._proc = None               # the daemon we started, or None if one was already running
        self._log_thread = None
        self._watching = threading.Event()

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- start and stop ----
    def open(self):
        """Make sure a daemon is running, then wake the robot. Exits with the end of the daemon's log if
        it dies or is too slow."""
        if self.running():
            self.say("A Reachy daemon is already running: using it (its output is not captured in a log)")
        else:
            self._start()
        self.wake()

    def close(self):
        """Put the robot to sleep, then stop the daemon. Each step runs even if the one before fails or a
        second Ctrl+C cuts it short: a daemon left running holds the robot's port until the next run."""
        self._watching.set()
        for step in (self.park, self._stop):
            try:
                step()
            except BaseException as exc:
                self.say(f"{type(exc).__name__} while shutting down; carrying on")

    def _start(self):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.log_dir / f"{datetime.now():%Y-%m-%d_%H-%M-%S}-daemon.log"
        self.say(f"Starting the Reachy daemon ({self.script.name}); its output, with times, goes to {self.log_path}")
        self._proc = subprocess.Popen([str(self.script)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      text=True, start_new_session=True)   # Ctrl+C here must not hit it: we stop it
        self._log_thread = threading.Thread(target=self._copy_stamped, daemon=True)
        self._log_thread.start()
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                self._log_thread.join(5)
                code = self._proc.returncode
                raise SystemExit(f"The daemon stopped on its own (exit {code}). End of {self.log_path.name}:\n"
                                 + "".join(self.log_path.read_text().splitlines(keepends=True)[-15:]))
            if self.running():
                self.say("The Reachy daemon is up")
                return
            time.sleep(0.5)
        self._stop()
        raise SystemExit(f"The daemon did not come up within {self.timeout:g} s. See {self.log_path.name}")

    def _copy_stamped(self):
        """The daemon's output into the log, line by line, with the time it arrived on each line."""
        with open(self.log_path, "w", buffering=1) as log, self._proc.stdout as pipe:
            for line in pipe:
                log.write(f"{datetime.now().isoformat(timespec='milliseconds')} {line}" if line.strip() else line)

    def _stop(self):
        """Stop the daemon like Ctrl+C would, then politely, then for good. Whichever way it was started."""
        wait = self.stop_wait
        pid = self._proc.pid if self._proc else self._listening_pid()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGKILL) if pid else ():
            try:
                os.kill(pid, sig)
            except ProcessLookupError:                       # already gone
                break
            if self._gone(pid, wait):
                break
            wait = 5.0
        if self._log_thread is not None:
            self._log_thread.join(5)                         # its last words are the shutdown

    def _gone(self, pid, wait):
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            if self._proc is not None:
                if self._proc.poll() is not None:
                    return True
            else:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return True
            time.sleep(0.1)
        return False

    def _listening_pid(self):
        out = subprocess.run(["lsof", "-nP", f"-iTCP:{self.PORT}", "-sTCP:LISTEN", "-t"],
                             capture_output=True, text=True).stdout.split()
        return int(out[0]) if out else None

    # ---- the robot ----
    def wake(self):
        """Wake the robot if it is asleep. Quitting puts it to sleep (motors off), and a daemon only wakes the
        robot when it starts itself, so every run does this. Does nothing when the motors are already on."""
        try:
            if self.motors_on():
                return
            self.say("Waking the Reachy…")
            self._post("/api/motors/set_mode/enabled")   # the wake_up move alone leaves them off: the head would not lift
            self._post("/api/move/play/wake_up")
            self._wait_for_moves()
        except Exception as exc:
            self.say(f"Couldn't wake the Reachy: {exc!r}")

    def park(self):
        """Put the robot to sleep (head down, motors off) and wait for it. If the daemon has lost the robot,
        say so and do nothing."""
        if not self.running():
            self.say("The Reachy isn't responding, so it can't be put to sleep: check its USB cable and power")
            return
        try:
            self.say("Putting the Reachy to sleep…")
            self._post("/api/move/play/goto_sleep")
            self._wait_for_moves()
        except Exception as exc:
            self.say(f"Couldn't put the Reachy to sleep: {exc!r}")

    def watch(self, say, period=5.0):
        """In a thread: tell the page (say(message, level)) when the daemon stops answering or comes back. The
        daemon stops when the robot's motors stop answering (a USB or power problem), and the head then just
        doesn't move: this says why. Ends when the daemon is closed."""
        threading.Thread(target=self._watch, args=(say, period), daemon=True).start()

    def _watch(self, say, period):
        was_up = True
        while not self._watching.wait(period):
            up = self.running() or self.running()            # two looks, so one slow answer isn't a failure
            if up != was_up:
                say("The Reachy came back" if up else
                    "The Reachy stopped answering (the daemon lost the motors). Check its USB cable and power, "
                    "then restart this program", "info" if up else "error")
                was_up = up

    # ---- the daemon's REST API ----
    def running(self):
        try:
            return b"running" in urllib.request.urlopen(self.URL + "/api/daemon/status", timeout=2).read()
        except Exception:
            return False

    def motors_on(self):
        """A robot that was put to sleep reports 'disabled'."""
        status = json.load(urllib.request.urlopen(self.URL + "/api/daemon/status", timeout=3))
        return status.get("backend_status", {}).get("motor_control_mode") == "enabled"

    def moving(self):
        """Is any move still running?"""
        return bool(json.load(urllib.request.urlopen(self.URL + "/api/move/running", timeout=3)))

    def _post(self, path):
        return json.load(urllib.request.urlopen(urllib.request.Request(self.URL + path, method="POST"), timeout=5))

    def _wait_for_moves(self, wait=15.0):
        deadline = time.monotonic() + wait
        self.sleep(0.5)                                      # a move is listed a moment after it is requested
        while time.monotonic() < deadline and self.moving():
            self.sleep(0.3)
