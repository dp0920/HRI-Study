"""The study: trials, the three warning conditions, and the CSV log (one file per participant).

A loop runs TRACK_FPS times a second. Each tick it finds the Sphero (tracker.py), checks the
current stick command against the maze walls (cbf.py) and, during a trial, logs what happened.
A predicted wall hit gives the trial's warning:

    haptic    the page vibrates the controller   page message {"type": "signal", "kind": "haptic"}
    visual    the Reachy swings its antennas     head.wiggle_antennas() (Reachy backend only)
    baseline  nothing

The stick's heading always reaches the Sphero. Its speed does too, except, in every condition (baseline
included): while the CBF predicts a wall hit only HIT_SPEED_FACTOR of it is sent, and while the Sphero
overlaps a wall it only moves for a stick pointing away from that wall (it can only back out). The
page answers each haptic signal with "signal_result" (did it vibrate?), which is logged too.

Log events (logs/<participant>.csv): trial_start, stick (the controller's left stick, as the page
sends it, about 10 a second), pos (the Sphero's position, POS_LOG_HZ a second), predicted_hit (the
system expects a wall hit; the warning goes out), signal_result, bump (the tracked Sphero touched a
wall), trial_end (note: exit, timeout or ended by the experimenter).
"""
import csv
import random
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config
from .cbf import WallBarrier
from .drive import floor_velocity, stick_to_drive


def plan(participant, maze_ids):
    """A participant's trials as [(condition, maze id), ...]: baseline (no warning) first, then the
    other conditions in a random order, with the bank's mazes in an independent random order, so which
    maze goes with which warning is random (there is one maze per condition). It is shuffled from the
    participant ID, so the same ID always gets the same plan, even after a restart."""
    rng = random.Random(f"{config.STUDY_SEED}:{participant}")
    conditions = [c for c in config.CONDITIONS if c != config.FIRST_CONDITION]
    mazes = list(maze_ids)
    rng.shuffle(conditions)
    rng.shuffle(mazes)
    conditions.insert(0, config.FIRST_CONDITION)
    return list(zip(conditions, mazes))


FIELDS = ["wall_time", "t", "participant", "trial", "condition", "maze", "event",
          "x_mm", "y_mm", "h_mm", "heading", "speed", "stick_x", "stick_y", "note"]


class TrialLog:
    """Appends rows to one participant's CSV. Every row is flushed at once, so a crash loses nothing."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.trials_so_far = self.count_trials(path)
        is_new = not path.exists()
        self.path = path
        self.file = open(path, "a", newline="")
        self.writer = csv.DictWriter(self.file, fieldnames=FIELDS)
        if is_new:
            self.writer.writeheader()

    @staticmethod
    def count_trials(path):
        """How many trials this participant's file has: the same participant again (e.g. after a restart)."""
        if not path.exists():
            return 0
        with open(path, newline="") as f:
            return sum(row["event"] == "trial_start" for row in csv.DictReader(f))

    def write(self, row):
        self.writer.writerow(row)
        self.file.flush()

    def close(self):
        self.file.close()


class Study:
    COMMANDS = ("drive", "trial_start", "trial_end", "signal_result")

    def __init__(self, state, sphero, tracker, head, log, out_dir=Path("."), clock=time.monotonic):
        self.state = state                      # AppState: the floor, the maze and its layout
        self.sphero = sphero                    # SpheroService
        self.tracker = tracker                  # SpheroTracker
        self.head = head                        # the Reachy's head (antennas), or None
        self.log = log
        self.out_dir = Path(out_dir)
        self.clock = clock
        self.send = lambda msg: None            # set by the server: a message to every page
        self.on_change = lambda: None           # set by the server: the full state to every page
        self._lock = threading.Lock()
        # the controller
        self.heading, self.speed, self.stick_t = 0, 0, None
        # the Sphero's position
        self.fix = self.fix_t = None
        self._barrier = self._barrier_for = None
        # trials
        self.participant, self.condition, self.trial = "", config.CONDITIONS[0], 0
        self.maze_id = 0                        # the bank maze of the current trial
        self.running, self.t0 = False, None
        self.warnings = self.bumps = 0
        self.violating = self.touching = False
        self.last_warn = self.last_pos = None
        self.signal_id = 0
        self.trial_log = None
        self.last_trial = None                  # summary of the last finished trial, for the round log
        self._antennas_busy = False

    # ---- what the page sees ----
    def to_dict(self):
        return {"participant": self.participant, "condition": self.condition,
                "conditions": list(config.CONDITIONS), "last_trial": self.last_trial,
                "rumble": {"ms": config.RUMBLE_MS, "strength": config.RUMBLE_STRENGTH}} | self.trial_dict()

    def trial_dict(self):
        left = None
        if self.running:
            left = max(0, round(config.TRIAL_SECONDS - (self.clock() - self.t0)))
        return {"trial": self.trial, "maze": self.maze_id, "running": self.running, "seconds_left": left,
                "warnings": self.warnings, "bumps": self.bumps}

    # ---- commands from the page ----
    def handle(self, name, msg):
        """Returns False when the pages need no new state (stick positions, signal results)."""
        match name:
            case "drive":
                self.drive(float(msg.get("x", 0)), float(msg.get("y", 0)))
                return False
            case "signal_result":
                self.signal_result(msg)
                return False
            case "trial_start":
                self.start_trial(msg.get("participant", ""), msg.get("condition", ""))
            case "trial_end":
                self.end_trial("ended")
        return True

    def position(self):
        """The Sphero's floor position (x, y) in mm, or None while the camera can't see it."""
        return None if self.fix is None else self.fix["mm"]

    def drive(self, x, y):
        """The stick, sent to the Sphero (slowed if it would hit a wall). During a trial every stick
        position is logged too, with the speed actually sent when that is less than the stick's."""
        heading, speed = stick_to_drive(x, y)
        if heading is not None:
            self.heading = heading
        self.speed = speed
        self.stick_t = self.clock()
        barrier, sent, note = self._current_barrier(), speed, ""
        if barrier is not None and self.position() is not None:
            sent, note = barrier.limit(self.position(), heading, speed)
        self.sphero.drive(heading, sent)
        with self._lock:
            if self.running:
                self._row("stick", stick=(x, y), note=note)

    def start_trial(self, participant, condition):
        participant = re.sub(r"[^A-Za-z0-9_-]", "", str(participant))
        if not participant:
            self.log.emit("Type a participant ID (letters, digits, - or _) to start a trial", "warn")
            return
        if condition == config.AUTO:            # the plan: this participant's next condition and its maze
            path = self.out_dir / config.LOG_DIR / f"{participant}.csv"
            done = self.trial if participant == self.participant and self.trial_log else TrialLog.count_trials(path)
            turns = plan(participant, [item.id for item in self.state.bank])
            if done >= len(turns):
                self.log.emit(f"{participant} has done all {len(turns)} trials. Pick a condition to run another", "warn")
                return
            condition, maze_id = turns[done]
            self.state.select_maze(maze_id)
        if condition not in config.CONDITIONS:
            self.log.emit(f"Pick a condition: {', '.join(config.CONDITIONS + (config.AUTO,))}", "warn")
            return
        if self.state.maze is None or self.state.layout is None:
            self.log.emit("There is no maze yet: finish the setup steps first", "warn")
            return
        with self._lock:
            if self.running:
                self.log.emit("A trial is already running: end it first", "warn")
                return
            if participant != self.participant or self.trial_log is None:
                if self.trial_log:
                    self.trial_log.close()
                self.trial_log = TrialLog(self.out_dir / config.LOG_DIR / f"{participant}.csv")
                self.participant, self.trial = participant, self.trial_log.trials_so_far
            self.trial += 1
            self.condition = condition
            self.running, self.t0 = True, self.clock()
            self.warnings = self.bumps = 0
            self.violating = self.touching = False
            self.last_warn = self.last_pos = None
            lay = self.state.layout
            self.maze_id = self.state.maze.maze_id
            self._row("trial_start", note=f"maze {self.maze_id}: {lay.cols}x{lay.rows}, cell {lay.cell_mm:.1f} mm")
        self.log.emit(f"Trial {self.trial} started: {participant}, {condition}, maze {self.maze_id}")
        if self.sphero.bolt is None:
            self.log.emit("The Sphero isn't connected", "warn")
        if self.fix is None:
            self.log.emit("The camera can't see the Sphero right now", "warn")

    def end_trial(self, reason):
        with self._lock:
            if not self.running:
                return
            self._finish(reason)

    def signal_result(self, msg):
        ok, kind, note = bool(msg.get("ok")), msg.get("kind", "?"), str(msg.get("note", ""))
        with self._lock:
            self._row("signal_result", note=f"#{msg.get('id')} {kind} {'played' if ok else 'failed'}"
                      + (f": {note}" if note else ""))
        if not ok:
            self.log.emit(f"The {kind} warning didn't play: {note}", "warn")

    # ---- the loop ----
    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        period = 1 / config.TRACK_FPS
        while True:
            started = time.monotonic()
            try:
                self.tick()
            except Exception as exc:
                self.log.emit(f"Study loop: {exc!r}", "error")
                time.sleep(1)
            time.sleep(max(0.0, period - (time.monotonic() - started)))

    def tick(self):
        now = self.clock()
        self._watchdog(now)

        fix = self.tracker.locate(self.state.floor, self.state.layout)
        if fix is not None:
            self.fix, self.fix_t = fix, now
        elif self.fix is not None and now - self.fix_t > config.TRACK_LOST_S:
            self.fix = None
            self.tracker.forget()

        h, violating, ended = None, False, False
        barrier = self._current_barrier()
        if self.fix is not None and barrier is not None:
            p = self.fix["mm"]
            h, violating = barrier.check(p, floor_velocity(self.heading, self.speed))
            violating = violating and self.speed > 0      # stopped: nothing is about to hit
            gap = barrier.gap(p)
            with self._lock:
                if self.running:
                    ended = self._trial_tick(now, p, h, violating, gap)

        with self._lock:
            if self.running and now - self.t0 >= config.TRIAL_SECONDS:
                self._finish("timeout")
                ended = True
        if ended:
            self.on_change()
        self.send({"type": "track", "sphero": self.fix, "h": None if h is None else round(h, 1),
                   "warn": violating, "study": self.trial_dict()})

    def _watchdog(self, now):
        """Stop the Sphero if the page stopped sending the stick (closed tab, controller unplugged)."""
        if self.speed > 0 and self.stick_t is not None and now - self.stick_t > config.DRIVE_TIMEOUT_S:
            self.speed = 0
            self.sphero.drive(None, 0)
            self.log.emit("No stick input from the page: Sphero stopped", "warn")

    def _current_barrier(self):
        maze, layout = self.state.maze, self.state.layout
        if maze is None or layout is None or (maze.cols, maze.rows) != (layout.cols, layout.rows):
            return None
        if self._barrier_for is None or self._barrier_for[0] is not maze or self._barrier_for[1] is not layout:
            self._barrier, self._barrier_for = WallBarrier.for_maze(maze, layout), (maze, layout)
        return self._barrier

    # ---- during a trial (called with the lock held) ----
    def _trial_tick(self, now, p, h, violating, gap):
        """Log what happened this tick. Returns True if the Sphero just left through the exit.
        gap: mm from the nearest drawn wall. A bump starts when it goes below 0 and ends only once it
        is back above BUMP_RELEASE_MM, so tracking jitter at the wall's edge isn't counted twice."""
        if violating and not self.violating and (
                self.last_warn is None or now - self.last_warn >= config.WARN_REFRACTORY_S):
            self.last_warn = now
            self.warnings += 1
            self._row("predicted_hit", p, h, self._give_signal())
        self.violating = violating
        touching = gap < (config.BUMP_RELEASE_MM if self.touching else 0)
        if touching and not self.touching:
            self.bumps += 1
            self._row("bump", p, h)
        self.touching = touching
        if self.last_pos is None or now - self.last_pos >= 1 / config.POS_LOG_HZ:
            self.last_pos = now
            self._row("pos", p, h)
        if self._at_exit(p):
            self._finish("exit")
            return True
        return False

    def _give_signal(self):
        """Give the trial's warning without waiting for it. Returns a note for the log."""
        self.signal_id += 1
        tag = f"#{self.signal_id} {self.condition}"
        match self.condition:
            case "haptic":
                self.send({"type": "signal", "id": self.signal_id, "kind": "haptic",
                           "ms": config.RUMBLE_MS, "strength": config.RUMBLE_STRENGTH})
                return f"{tag}: sent to the page"
            case "visual" if self.head is None or not hasattr(self.head, "wiggle_antennas"):
                return f"{tag}: not given, no Reachy"
            case "visual" if self._antennas_busy:
                return f"{tag}: not given, antennas still moving"
            case "visual":
                self._antennas_busy = True
                threading.Thread(target=self._wiggle, daemon=True).start()
                return f"{tag}: antennas"
            case _:
                return f"{tag}: no warning by design"

    def _wiggle(self):
        try:
            self.head.wiggle_antennas()
        except Exception as exc:
            self.log.emit(f"Antennas: {exc!r}", "error")
        finally:
            self._antennas_busy = False

    def _at_exit(self, p):
        """True once the Sphero's centre is past the maze's near edge, in the exit cell's column."""
        lay = self.state.layout
        x0, y0 = lay.origin
        exit_left = x0 + self.state.maze.exit_col * lay.cell_mm
        return exit_left <= p[0] <= exit_left + lay.cell_mm and p[1] < y0 - config.SPHERO_MM / 2

    def _finish(self, reason):
        self._row("trial_end", note=f"{reason}; {self.warnings} warnings, {self.bumps} bumps")
        self.last_trial = {"participant": self.participant, "trial": self.trial, "condition": self.condition,
                           "seconds": round(self.clock() - self.t0, 1), "bumps": self.bumps,
                           "warnings": self.warnings, "reason": reason}
        self.running = False
        self.speed = 0
        self.sphero.drive(None, 0)
        self.log.emit(f"Trial {self.trial} over ({reason}): {self.warnings} warnings, {self.bumps} bumps")

    def _row(self, event, p=None, h=None, note="", stick=None):
        if self.trial_log is None:
            return
        self.trial_log.write({
            "wall_time": datetime.now().isoformat(timespec="milliseconds"),
            "t": round(self.clock() - self.t0, 3) if self.t0 is not None else "",
            "participant": self.participant, "trial": self.trial, "condition": self.condition,
            "maze": self.maze_id, "event": event,
            "x_mm": "" if p is None else round(p[0], 1), "y_mm": "" if p is None else round(p[1], 1),
            "h_mm": "" if h is None else round(h, 1),
            "heading": self.heading if self.speed else "", "speed": self.speed,
            "stick_x": "" if stick is None else round(stick[0], 3),
            "stick_y": "" if stick is None else round(stick[1], 3), "note": note,
        })
