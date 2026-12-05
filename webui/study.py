"""Trials, warnings and the per-participant CSV log. A loop finds the Sphero, applies the wall rule, and warns on predicted hits."""
import csv
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config
from .drive import stick_to_drive
from .walls import Walls


GOAL_ROUTES = {"near": "far-left to near-right", "far": "near-right to far-left"}

FIELDS = ["wall_time", "t", "participant", "trial", "condition", "maze", "event",
          "x_mm", "y_mm", "h_mm", "heading", "speed", "stick_x", "stick_y", "note"]


class TrialLog:
    """Appends rows to one participant's CSV."""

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
        """How many trials the file already has."""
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

    def __init__(self, state, sphero, tracker, log, out_dir=Path("."), clock=time.monotonic, speaker=None):
        self.state = state
        self.sphero = sphero
        self.tracker = tracker
        self.speaker = speaker # plays the audio warning; None: the page does
        self.log = log
        self.out_dir = Path(out_dir)
        self.clock = clock
        self.send = lambda msg: None # set by the server
        self.on_change = lambda: None # set by the server
        self._lock = threading.Lock()
        # the controller
        self.heading, self.speed, self.stick_t = 0, 0, None
        # the Sphero's position
        self.fix = self.fix_t = None
        self._walls = self._walls_for = None
        # trials
        self.participant, self.condition, self.trial = "", config.CONDITIONS[0], 0
        self.maze_id = 0 # current maze
        self.running, self.t0 = False, None
        self.warnings = self.bumps = 0
        self.violating = self.touching = False
        self.last_warn = self.last_pos = None
        self.entered = False
        self.goal = "near"
        self.signal_id = 0
        self.trial_log = None
        self.trials = [] # every finished trial since the app started
        self.round = None # practice, 1, 2 or 3

    def to_dict(self):
        next_start = "far-left" if len(self.trials) % 2 == 0 else "near-right"
        return {"trials": self.trials, "next_start": next_start} | self.trial_dict()

    def trial_dict(self):
        left = None
        if self.running:
            left = max(0, round(config.TRIAL_SECONDS - (self.clock() - self.t0)))
        return {"trial": self.trial, "maze": self.maze_id, "running": self.running, "seconds_left": left,
                "round": self.round,
                "warnings": self.warnings, "bumps": self.bumps, "goal": self.goal}

    def handle(self, name, msg):
        """Returns false when the pages need no new state."""
        match name:
            case "drive":
                self.drive(float(msg.get("x", 0)), float(msg.get("y", 0)))
                return False
            case "signal_result":
                self.signal_result(msg)
                return False
            case "trial_start":
                self.start_trial(msg.get("participant", ""), msg.get("condition", ""), msg.get("round"))
            case "trial_end":
                self.end_trial("ended")
        return True

    def position(self):
        return None if self.fix is None else self.fix["mm"]

    def drive(self, x, y):
        heading, speed = stick_to_drive(x, y)
        if heading is not None:
            self.heading = heading
        self.speed = speed
        self.stick_t = self.clock()
        with self._lock:
            if self.running:
                self._row("stick", stick=(x, y))

    def start_trial(self, participant, condition, round_id=None):
        participant = re.sub(r"[^A-Za-z0-9_-]", "", str(participant))
        if not participant:
            self.log.emit("Type a participant ID (letters, digits, - or _) to start a trial", "warn")
            return
        if condition not in config.CONDITIONS:
            self.log.emit(f"Pick a condition: {', '.join(config.CONDITIONS)}", "warn")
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
            self.round = None if round_id in (None, "") else str(round_id)
            self.running, self.t0 = True, self.clock()
            self.warnings = self.bumps = 0
            self.violating = self.touching = False
            self.last_warn = self.last_pos = None
            self.entered = False                # the exit only counts after entering the maze
            self.goal = "near" if len(self.trials) % 2 == 0 else "far"
            lay = self.state.layout
            self.maze_id = self.state.maze.maze_id
            route = GOAL_ROUTES[self.goal]
            self._row("trial_start", note=f"maze {self.maze_id}: {lay.cols}x{lay.rows}, cell {lay.cell_mm:.1f} mm, "
                                          f"near-left corner at ({lay.origin[0]:.1f}, {lay.origin[1]:.1f}) mm, {route}")
        self.log.emit(f"Trial {self.trial} started: {participant}, {condition}, maze {self.maze_id}, {route}")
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
            if self._walls is not None:
                self._walls.forget()

        gap, limited, ended = None, False, False
        heading, speed = (self.heading if self.speed else None), self.speed
        walls = self._current_walls()
        if walls is not None:
            if fix is not None:
                walls.see(fix["mm"], now)
            heading, speed, limited = walls.command(heading, speed)
        self.sphero.drive(heading, speed)
        if self.fix is not None and walls is not None:
            gap = walls.gap()
            with self._lock:
                if self.running:
                    ended = self._trial_tick(now, self.fix["mm"], gap, limited)

        with self._lock:
            if self.running and now - self.t0 >= config.TRIAL_SECONDS:
                self._finish("timeout")
                ended = True
        if ended:
            self.on_change()
        self.send({"type": "track", "sphero": self.fix, "h": None if gap is None else round(gap, 1),
                   "warn": limited, "study": self.trial_dict()})

    def _watchdog(self, now):
        """Stop the Sphero if the page stops sending the stick."""
        if self.speed > 0 and self.stick_t is not None and now - self.stick_t > config.DRIVE_TIMEOUT_S:
            self.speed = 0
            self.log.emit("No stick input from the page: Sphero stopped", "warn")

    def _current_walls(self):
        maze, layout = self.state.maze, self.state.layout
        if maze is None or layout is None or (maze.cols, maze.rows) != (layout.cols, layout.rows):
            return None
        if self._walls_for is None or self._walls_for[0] is not maze or self._walls_for[1] is not layout:
            self._walls, self._walls_for = Walls.for_maze(maze, layout), (maze, layout)
            if self.position() is not None:
                self._walls.see(self.position(), self.clock())
        return self._walls

    # during a trial (called with the lock held)
    def _trial_tick(self, now, p, gap, limited):
        h = gap
        if limited and not self.violating and (
                self.last_warn is None or now - self.last_warn >= config.WARN_REFRACTORY_S):
            self.last_warn = now
            self.warnings += 1
            self._row("predicted_hit", p, h, self._give_signal())
        self.violating = limited
        touching = gap < (config.BUMP_RELEASE_MM if self.touching else 0)
        if touching and not self.touching:
            self.bumps += 1
            self._row("bump", p, h)
        self.touching = touching
        if self.last_pos is None or now - self.last_pos >= 1 / config.POS_LOG_HZ:
            self.last_pos = now
            self._row("pos", p, h)
        if not self.entered and self._in_maze(p):
            self.entered = True
        if self.entered and self._at_exit(p):
            self._finish("exit")
            return True
        return False

    def _give_signal(self):
        self.signal_id += 1
        tag = f"#{self.signal_id} {self.condition}"
        match self.condition:
            case "haptic":
                self.send({"type": "signal", "id": self.signal_id, "kind": "haptic",
                           "ms": config.RUMBLE_MS, "strength": config.RUMBLE_STRENGTH})
                return f"{tag}: sent to the page"
            case "audio":
                if config.AUDIO_FROM_REACHY and self.speaker is not None:
                    try:
                        self.speaker.play()
                        return f"{tag}: played on the Reachy"
                    except Exception as exc:
                        self.log.emit(f"The Reachy couldn't play the warning ({exc}): using the laptop", "warn")
                self.send({"type": "signal", "id": self.signal_id, "kind": "audio",
                           "ms": config.BEEP_MS, "hz": config.BEEP_HZ, "volume": config.BEEP_VOLUME,
                           "count": config.BEEP_COUNT, "gap_ms": config.BEEP_GAP_MS})
                return f"{tag}: sent to the page"
            case _:
                return f"{tag}: no warning by design"

    def _in_maze(self, p):
        """True while the Sphero is inside the maze outline."""
        lay = self.state.layout
        x0, y0 = lay.origin
        return x0 <= p[0] <= x0 + lay.cols * lay.cell_mm and y0 <= p[1] <= y0 + lay.rows * lay.cell_mm

    def _at_exit(self, p):
        """True once the Sphero is out through this trial's goal gap."""
        lay, maze = self.state.layout, self.state.maze
        x0, y0 = lay.origin
        col = maze.exit_col if self.goal == "near" else maze.entrance_col
        left = x0 + col * lay.cell_mm
        if not left <= p[0] <= left + lay.cell_mm:
            return False
        if self.goal == "near":
            return p[1] < y0 - config.SPHERO_MM / 2
        return p[1] > y0 + lay.rows * lay.cell_mm + config.SPHERO_MM / 2

    def _finish(self, reason):
        self._row("trial_end", note=f"{reason}; {self.warnings} warnings, {self.bumps} bumps")
        self.trials.append({"participant": self.participant, "trial": self.trial, "condition": self.condition,
                            "seconds": round(self.clock() - self.t0, 1), "bumps": self.bumps,
                            "warnings": self.warnings, "reason": reason, "round": self.round})
        self.running = False
        self.speed = 0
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
