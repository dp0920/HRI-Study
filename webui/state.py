"""The setup steps and the maze, with no I/O. Steps: find the marker's CORNERS, CHECK the maze, DONE."""
import numpy as np
from floor import FloorPlane          # src/reachy/floor.py

from . import config
from .maze import clamp, load_bank
from .walls import wall_segments_mm

PHASES = ("CORNERS", "CHECK", "DONE")

PROMPT_AIM_HEAD = "Tilt the head until the floor, the Sphero and the ArUco marker are in view, then click Detect marker"
PROMPT_AIM_HAND = "Point the camera at the floor so the Sphero and the ArUco marker are in view, then click Detect marker"
PROMPT_NO_MARKER = "No ArUco marker found. Try again"


class AppState:
    def __init__(self, frame_size, head, log, pitch=config.PITCH,
                 bank=None, maze_id=None, focal_px=None):
        self.frame_w, self.frame_h = frame_size
        self.focal_px = focal_px          # the camera's known focal length, or None to guess it
        self.head = head
        self.log = log
        self.pitch = clamp(pitch, -config.PITCH_LIMIT, config.PITCH_LIMIT)
        self.bank = load_bank() if bank is None else bank
        self.maze_id = self.bank[0].maze_id if maze_id is None else maze_id
        if self.maze_id not in self.maze_ids():
            raise ValueError(f"there is no maze {self.maze_id} in the bank")
        self.phase = "CORNERS"
        self.floor = self.layout = self.maze = None
        self.segments = []
        self.prompt = self.aim_prompt()

    def maze_ids(self):
        return [item.maze_id for item in self.bank]

    def aim_prompt(self):
        return PROMPT_AIM_HEAD if self.head else PROMPT_AIM_HAND

    def start(self):
        if self.head:
            self.head.set_pitch(self.pitch)
            self.log.emit(f"pitch = {self.pitch}")
        self.log.emit(self.prompt, "prompt")

    def to_dict(self):
        maze = None
        if self.maze:
            maze = self.maze.to_dict() | {"cell_mm": self.layout.cell_mm, "segments": self.segments}
        return {
            "frame": {"width": self.frame_w, "height": self.frame_h},
            "has_head": self.head is not None,
            "phase": self.phase,
            "step": PHASES.index(self.phase) + 1,
            "bank": {"ids": self.maze_ids(), "id": self.maze_id},
            "maze": maze,
            "prompt": self.prompt,
        }

    def set_prompt(self, text, level="prompt"):
        self.prompt = text
        self.log.emit(text, level)

    def go(self, phase):
        self.phase = phase
        match phase:
            case "CORNERS":
                self.floor = self.layout = self.maze = None
                self.segments = []
                self.set_prompt(self.aim_prompt())
            case "CHECK":
                self.build_maze()
            case "DONE":
                self.set_prompt(self.ready_text())

    def set_marker(self, corners):
        """Build the floor from the detected marker corners (None if not seen) and show the maze."""
        if self.phase != "CORNERS":
            return False
        floor = None if corners is None else FloorPlane.from_marker(
            corners, config.MARKER_MM, frame_size=(self.frame_w, self.frame_h), focal_px=self.focal_px)
        if floor is None:
            self.set_prompt(PROMPT_NO_MARKER, "warn")
            return True
        self.floor = floor
        self.log.emit(f"ArUco marker found ({config.MARKER_MM:g} mm)")
        self.go("CHECK")
        return True

    def handle_command(self, name, args=None):
        args = args or {}
        match name:
            case "accept":
                if self.phase == "CHECK" and self.maze:
                    self.go("DONE")
            case "recalibrate":
                self.go("CORNERS")
            case "maze":
                self.select_maze(args.get("id"))
            case "tilt_up":
                self.tilt(-config.PITCH_STEP)
            case "tilt_down":
                self.tilt(config.PITCH_STEP)
            case _:
                raise ValueError(f"unknown command {name!r}")

    def tilt(self, delta):
        if self.head is None:
            self.log.emit("This camera has no head to tilt: move it by hand, then recalibrate", "warn")
            return
        wanted = self.pitch + delta
        new = clamp(wanted, -config.PITCH_LIMIT, config.PITCH_LIMIT)
        if new != self.pitch:
            self.pitch = new
            self.head.set_pitch(new)
            self.log.emit(f"pitch = {new}")
            if self.phase != "CORNERS":          # the floor moved in the picture
                self.log.emit("The camera moved, so the marker has to be found again", "warn")
                self.go("CORNERS")
        if new != wanted:
            self.log.emit(f"pitch limit reached (±{config.PITCH_LIMIT}°)", "warn")

    def select_maze(self, maze_id):
        try:
            maze_id = int(maze_id)
        except (TypeError, ValueError):
            maze_id = None
        if maze_id not in self.maze_ids():
            self.log.emit(f"There is no maze {maze_id!r}: pick one of {self.maze_ids()}", "warn")
            return
        self.maze_id = maze_id
        self.log.emit(f"maze {maze_id} selected")
        if self.floor is not None and self.phase in ("CHECK", "DONE"):
            self.build_maze()

    def current_maze(self):
        return next(item for item in self.bank if item.maze_id == self.maze_id)

    def ready_text(self):
        item = self.current_maze()
        return f"Ready: maze {item.maze_id} ({item.cols} × {item.rows}, cells {item.cell_mm / 10:.1f} cm)"

    def build_maze(self):
        item = self.current_maze()
        self.layout = self.floor.place_maze(item.cols, item.rows, item.cell_mm, item.entrance_col, config.MARKER_MM,
                                            config.MAZE_GAP_MM, self.frame_w, self.frame_h)
        if self.layout is None:
            self.maze, self.segments = None, []
            self.phase = "CHECK"
            self.set_prompt(f"Maze {item.maze_id} doesn't fit in view beyond the marker: move the marker nearer the "
                            "camera, or aim the camera so more floor is in view, then recalibrate", "warn")
            return
        self.maze = item
        self.segments = self.wall_segments()
        self.log.emit(f"maze {item.maze_id}: {item.cols}x{item.rows}, cell {item.cell_mm:.1f} mm")
        if self.phase == "DONE":
            self.prompt = self.ready_text()
        else:
            self.set_prompt(f"Maze {item.maze_id} lies just beyond the marker. Does it look right? "
                            "Put the Sphero on the gap in the far wall for the first trial")

    def wall_segments(self):
        """Every wall in frame pixels."""
        cell = self.layout.cell_mm
        ends = wall_segments_mm(self.maze, self.layout)        # (N, 2 ends, 2)
        px, _ = self.floor.project(ends.reshape(-1, 2))
        mids = ends.mean(axis=1)
        p0, _ = self.floor.project(mids)
        p1, _ = self.floor.project(mids + [cell / 4, 0])
        px_per_mm = np.linalg.norm(p1 - p0, axis=1) / (cell / 4)
        thick = np.maximum(2, np.round(config.WALL_FRAC * cell * px_per_mm))
        px = px.reshape(-1, 4)
        return [[round(float(v), 1) for v in px[i]] + [int(thick[i])] for i in range(len(px))]
