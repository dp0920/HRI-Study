"""Trials and the per-participant CSV log. A loop finds the Sphero and stops it at the walls; during a trial each stop counts as a bump and gives the warning."""
import csv
import math
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from . import config
from . import walls
from .drive import stick_to_drive


PUSH_START, PUSH_END = 0.5, 0.2   # how hard the stick pushes into a wall (0-1) to start and end a bump
GOAL_ROUTES = {"near": "far-left to near-right", "far": "near-right to far-left"}

FIELDS = ["wall_time", "t", "participant", "trial", "condition", "maze", "event",
          "x_px", "y_px", "heading", "speed", "stick_x", "stick_y", "drive_heading", "drive_speed", "cell",
          "aim_offset", "note"]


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
        self.vel = (0.0, 0.0)          # px/s on screen
        self.cell = None               # the maze cell it is in (row, col)
        self.driving = (None, 0)       # the last (heading, speed) after the wall rule
        self._aim_ref = None           # (time, position, heading) for correcting the aim while driving
        self._last = None              # (time, position) of the previous fix
        # trials
        self.participant, self.condition, self.trial = "", config.CONDITIONS[0], 0
        self.maze_id = 0 # current maze
        self.running, self.t0 = False, None
        self.last_pos = None
        self.entered = False
        self.bumps, self.pressing, self.push, self.signal_id = 0, False, 0.0, 0
        self.goal = "near"
        self.trial_log = None
        self.trials = [] # every finished trial since the app started
        self.round = None # 1, 2 or 3

    def to_dict(self):
        next_start = "far-left" if len(self.trials) % 2 == 0 else "near-right"
        return {"trials": self.trials, "next_start": next_start} | self.trial_dict()

    def trial_dict(self):
        left = None
        if self.running:
            left = max(0, round(config.TRIAL_SECONDS - (self.clock() - self.t0)))
        return {"trial": self.trial, "maze": self.maze_id, "running": self.running, "seconds_left": left,
                "round": self.round, "goal": self.goal, "bumps": self.bumps}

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
        return None if self.fix is None else self.fix["px"][:2]

    def drive(self, x, y):
        heading, speed = stick_to_drive(x, y)
        if heading is not None:
            self.heading = heading
        self.speed = speed
        self.stick_t = self.clock()
        self._send_drive()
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
            self.last_pos = None
            self.entered = False                # the exit only counts after entering the maze
            self.bumps, self.pressing = 0, False
            self.goal = "near" if len(self.trials) % 2 == 0 else "far"
            box, maze = self.state.box, self.state.maze
            self.maze_id = maze.maze_id
            route = GOAL_ROUTES[self.goal]
            self._row("trial_start", note=f"maze {self.maze_id}: {maze.cols}x{maze.rows}, cell {box.cell:.1f} px, "
                                          f"top-left corner at ({box.x0:.1f}, {box.y0:.1f}) px, {route}")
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

    # the loop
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

        fix = self.tracker.locate()
        if fix is not None:
            self.fix, self.fix_t = fix, now
        elif self.fix is not None and now - self.fix_t > config.TRACK_LOST_S:
            self.fix = None
            self.tracker.forget()
        self._follow(now, fix)
        self._send_drive()

        ended = False
        with self._lock:
            if self.running and self.fix is not None:
                ended = self._trial_tick(now, self.position())
            if self.running and now - self.t0 >= config.TRIAL_SECONDS:
                self._finish("timeout")
                ended = True
        if ended:
            self.on_change()
        self.send({"type": "track", "sphero": self.fix, "study": self.trial_dict()})

    def _send_drive(self):
        """Send the stick to the Sphero, stopped at the walls. During a trial it also stops if the camera loses it."""
        heading, speed, push = (self.heading if self.speed else None), self.speed, 0.0
        if self.fix is None:
            if self.running:
                heading, speed = None, 0
        elif self.cell is not None:
            near = walls.walls_ahead(self.state.maze, self.state.box, self.cell, *self.position(), self.vel)
            heading, speed, push = walls.block(heading, speed, near, self.vel)
        self.push, self.driving = push, (heading, speed)
        self.sphero.drive(heading, speed)

    def _follow(self, now, fix):
        """Update the Sphero's speed, its maze cell and the aim from the newest camera fix (None if not seen)."""
        if self.fix is None:
            self.vel, self.cell, self._aim_ref, self._last = (0.0, 0.0), None, None, None
            return
        if fix is None:
            return
        p = self.position()
        if self._last is not None and now > self._last[0]:
            dt = now - self._last[0]
            inst = ((p[0] - self._last[1][0]) / dt, (p[1] - self._last[1][1]) / dt)
            self.vel = ((inst[0] + self.vel[0]) / 2, (inst[1] + self.vel[1]) / 2)    # lightly smoothed
        self._last = (now, p)
        self.cell = walls.next_cell(self.state.maze, self.state.box, self.cell, *p)
        self._correct_aim(now, p)

    def _correct_aim(self, now, p):
        """While it drives straight, turn the aim by part of the gap between where it was sent and where it went."""
        heading, speed = self.driving
        if heading is None or not speed or self.push:
            self._aim_ref = None
            return
        if self._aim_ref is None or self._aim_ref[2] != heading:
            self._aim_ref = (now + config.AIM_SETTLE_S, None, heading)   # let it turn and speed up first
            return
        t0, p0, _ = self._aim_ref
        if now < t0:
            return
        if p0 is None:
            self._aim_ref = (now, p, heading)
            return
        moved = (p[0] - p0[0], p[1] - p0[1])
        if now - t0 < 0.3 or math.hypot(*moved) < config.AIM_MIN_PX:
            return
        went = math.degrees(math.atan2(moved[0], -moved[1]))
        error = (went - heading + 180) % 360 - 180
        self.sphero.aim_offset = round(self.sphero.aim_offset - config.AIM_GAIN * error) % 360
        self._aim_ref = (now, p, heading)

    def _watchdog(self, now):
        """Stop the Sphero if the page stops sending the stick."""
        if self.speed > 0 and self.stick_t is not None and now - self.stick_t > config.DRIVE_TIMEOUT_S:
            self.speed = 0
            self.sphero.drive(None, 0)
            self.log.emit("No stick input from the page: Sphero stopped", "warn")

    # during a trial (called with the lock held)
    def _trial_tick(self, now, p):
        pressing = self.push > (PUSH_END if self.pressing else PUSH_START)
        if pressing and not self.pressing:          # a wall just stopped it: count it and warn
            self.bumps += 1
            self._row("bump", p, self._give_signal())
        self.pressing = pressing
        if self.last_pos is None or now - self.last_pos >= 1 / config.POS_LOG_HZ:
            self.last_pos = now
            self._row("pos", p)
        if not self.entered and self._in_maze(p):
            self.entered = True
        if self.entered and self._at_exit(p):
            self._finish("exit")
            return True
        return False

    def _give_signal(self):
        """Give the trial's warning: on the Reachy for audio if it can, otherwise on the page. Returns a note for the log."""
        if self.condition == "baseline":
            return "no warning by design"
        self.signal_id += 1
        tag = f"#{self.signal_id} {self.condition}"
        if self.condition == "audio" and config.AUDIO_FROM_REACHY and self.speaker is not None:
            try:
                self.speaker.play()
                return f"{tag}: played on the Reachy"
            except Exception as exc:
                self.log.emit(f"The Reachy couldn't play the warning ({exc}): using the laptop", "warn")
        msg = {"type": "signal", "id": self.signal_id, "kind": self.condition}
        if self.condition == "haptic":
            msg |= {"ms": config.RUMBLE_MS, "strength": config.RUMBLE_STRENGTH}
        else:
            msg |= {"ms": config.BEEP_MS, "hz": config.BEEP_HZ, "volume": config.BEEP_VOLUME,
                    "count": config.BEEP_COUNT, "gap_ms": config.BEEP_GAP_MS}
        self.send(msg)
        return f"{tag}: sent to the page"

    def _in_maze(self, p):
        """True while the Sphero is inside the maze outline."""
        box, maze = self.state.box, self.state.maze
        return (box.x0 <= p[0] <= box.x0 + maze.cols * box.cell
                and box.y0 <= p[1] <= box.y0 + maze.rows * box.cell)

    def _at_exit(self, p):
        """True once the Sphero is out through this trial's goal gap."""
        box, maze = self.state.box, self.state.maze
        col = maze.exit_col if self.goal == "near" else maze.entrance_col
        left = box.x0 + col * box.cell
        if not left <= p[0] <= left + box.cell:
            return False
        if self.goal == "near":                    # the near gap is at the bottom of the screen
            return p[1] > box.y0 + maze.rows * box.cell + box.cell / 4
        return p[1] < box.y0 - box.cell / 4

    def _finish(self, reason):
        self._row("trial_end", note=f"{reason}; {self.bumps} bumps")
        self.trials.append({"participant": self.participant, "trial": self.trial, "condition": self.condition,
                            "seconds": round(self.clock() - self.t0, 1), "bumps": self.bumps,
                            "reason": reason, "round": self.round})
        self.running = False
        self.speed = 0
        self.sphero.drive(None, 0)
        self.log.emit(f"Trial {self.trial} over ({reason}): {self.bumps} bumps")

    def _row(self, event, p=None, note="", stick=None):
        if self.trial_log is None:
            return
        self.trial_log.write({
            "wall_time": datetime.now().isoformat(timespec="milliseconds"),
            "t": round(self.clock() - self.t0, 3) if self.t0 is not None else "",
            "participant": self.participant, "trial": self.trial, "condition": self.condition,
            "maze": self.maze_id, "event": event,
            "x_px": "" if p is None else round(p[0], 1), "y_px": "" if p is None else round(p[1], 1),
            "heading": self.heading if self.speed else "", "speed": self.speed,
            "stick_x": "" if stick is None else round(stick[0], 3),
            "stick_y": "" if stick is None else round(stick[1], 3),
            "drive_heading": "" if self.driving[0] is None else self.driving[0], "drive_speed": self.driving[1],
            "cell": "" if self.cell is None else f"{self.cell[0]}:{self.cell[1]}",
            "aim_offset": getattr(self.sphero, "aim_offset", ""), "note": note,
        })
