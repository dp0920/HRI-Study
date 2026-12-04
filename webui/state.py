"""The guided setup and the maze, with no I/O: the server feeds it clicks and commands.

Steps (phase):
  AIM      point the camera at the floor (tilt the Reachy's head, or move the phone by hand)
  CORNERS  the camera finds the ArUco marker's 4 corners (or you click them)
  CHECK    the study's fixed maze is drawn in perspective just beyond the marker; check the scale
  DONE     ready; clicking the video marks where the floor ends (e.g. a wall)
The marker is always config.MARKER_MM wide. The maze is one of the fixed bank (maze_bank.py): the
same walls, size and place relative to the marker every time. The Sphero is put on the far-left gap for the first trial; trials then alternate direction (see study.py).
"""
import numpy as np
from floor import FloorPlane          # src/reachy/floor.py

from . import config
from .maze import clamp
from .maze_bank import load_bank

PHASES = ("AIM", "CORNERS", "CHECK", "DONE")
CORNER_NAMES = ("near-left", "near-right", "far-right", "far-left")

PROMPT_AIM_HEAD = "Tilt the head until the floor, the Sphero and the ArUco marker are in view, then click Next"
PROMPT_AIM_HAND = "Point the camera at the floor so the Sphero and the ArUco marker are in view, then click Next"
PROMPT_BAD_CORNERS = ("Those 4 points don't make a square. Click the corners in order: "
                      "near-left, near-right, far-right, far-left")
PROMPT_MARKER = ("Lay the ArUco marker flat in view of the camera, then click Detect marker "
                 "(or click its four corners by hand, near-left first)")
PROMPT_NO_MARKER = ("No ArUco marker found. Is the whole square in view, flat, and lit without glare? "
                    "Try again, or click its four corners by hand")
PROMPT_NOT_FLOOR = "That point is above the horizon, so it isn't floor. Click lower"


class AppState:
    def __init__(self, frame_size, head, log, backend="fake", pitch=config.PITCH,
                 bank=None, maze_id=None):
        self.frame_w, self.frame_h = frame_size
        self.head = head                  # None: the camera is aimed by hand
        self.log = log
        self.backend = backend
        self.pitch = clamp(pitch, -config.PITCH_LIMIT, config.PITCH_LIMIT)
        self.bank = load_bank() if bank is None else bank      # the study's fixed mazes
        self.maze_id = self.bank[0].id if maze_id is None else maze_id
        if self.maze_id not in [item.id for item in self.bank]:
            raise ValueError(f"there is no maze {self.maze_id} in the bank")
        self.rect_mm = (float(config.MARKER_MM), float(config.MARKER_MM))    # the marker, a square
        self.phase = "AIM"
        self.clicks = []
        self.floor = self.layout = self.maze = self.floor_end_y = None
        self.segments = []
        self.prompt = self.aim_prompt()

    def aim_prompt(self):
        return PROMPT_AIM_HEAD if self.head else PROMPT_AIM_HAND

    def start(self):
        if self.head:
            self.head.set_pitch(self.pitch)
            self.log.emit(f"pitch = {self.pitch}")
        self.log.emit(self.prompt, "prompt")

    # ---- what the page sees ----
    def to_dict(self):
        maze = None
        if self.maze:
            maze = self.maze.to_dict() | {"cell_mm": self.layout.cell_mm, "segments": self.segments}
        return {
            "backend": self.backend,
            "frame": {"width": self.frame_w, "height": self.frame_h},
            "has_head": self.head is not None,
            "pitch": self.pitch,
            "pitch_limit": config.PITCH_LIMIT,
            "phase": self.phase,
            "step": PHASES.index(self.phase) + 1,
            "clicks": [list(p) for p in self.clicks],
            "corner_names": list(CORNER_NAMES),
            "marker_mm": config.MARKER_MM,
            "sphero_mm": config.SPHERO_MM,
            "floor_end": self.floor_end_y is not None,
            "bank": {"ids": [item.id for item in self.bank], "id": self.maze_id},
            "maze": maze,
            "prompt": self.prompt,
        }

    def set_prompt(self, text, level="prompt"):
        self.prompt = text
        self.log.emit(text, level)

    def go(self, phase):
        self.phase = phase
        match phase:
            case "AIM":
                self.set_prompt(self.aim_prompt())
            case "CORNERS":
                self.clear_floor()
                self.prompt_corner()
            case "CHECK":
                self.build_maze()
            case "DONE":
                self.set_prompt(self.ready_text() + ". Click where the floor ends to keep the maze off a wall")

    def prompt_corner(self, warning=None):
        i = len(self.clicks)
        text = f"Click the {CORNER_NAMES[i].upper()} corner of the {config.MARKER_MM:g} mm marker ({i + 1} of 4)"
        if i == 0 and not warning:
            text = PROMPT_MARKER
        if warning:
            self.set_prompt(f"{warning}. {text}", "warn")
        else:
            self.set_prompt(text)

    def clear_floor(self):
        self.clicks = []
        self.floor = self.layout = self.maze = self.floor_end_y = None
        self.segments = []

    # ---- input ----
    def handle_click(self, x, y):
        """Returns True if the click did something."""
        if not (0 <= x < self.frame_w and 0 <= y < self.frame_h):
            return False
        match self.phase:
            case "CORNERS":
                self.clicks.append((x, y))
                if len(self.clicks) < 4:
                    self.prompt_corner()
                    return True
                floor = FloorPlane.from_clicks(self.clicks, *self.rect_mm, frame_size=(self.frame_w, self.frame_h))
                if floor is None:
                    self.clicks = []
                    self.prompt_corner(PROMPT_BAD_CORNERS)
                    return True
                self.floor, self.clicks = floor, []
                self.go("CHECK")
                return True
            case "CHECK" | "DONE" if self.floor is not None and self.maze is not None:
                y_end = self.floor.floor_point_from_pixel((x, y))
                if y_end is None:
                    self.set_prompt(PROMPT_NOT_FLOOR, "warn")
                    return True
                self.floor_end_y = y_end
                self.log.emit(f"floor ends {y_end:.0f} mm beyond the marker's near edge")
                self.build_maze()
                return True
        return False

    def set_marker(self, corners):
        """The camera's answer to "Detect marker": the marker's 4 corners (marker order), or None if
        it was not seen. Builds the floor from it and shows the maze."""
        if self.phase != "CORNERS":
            return False
        floor = None if corners is None else FloorPlane.from_marker(corners, self.rect_mm[0],
                                                                    frame_size=(self.frame_w, self.frame_h))
        if floor is None:
            self.set_prompt(PROMPT_NO_MARKER, "warn")
            return True
        self.floor, self.clicks = floor, []
        self.log.emit(f"ArUco marker found ({self.rect_mm[0]:g} mm)")
        self.go("CHECK")
        return True

    def handle_command(self, name, args=None):
        args = args or {}
        match name:
            case "next":
                if self.phase == "AIM":
                    self.go("CORNERS")
            case "back":
                previous = {"CORNERS": "AIM", "CHECK": "CORNERS", "DONE": "CHECK"}
                if self.phase == "CORNERS":
                    self.clear_floor()
                if self.phase == "DONE":
                    self.phase = "CHECK"
                    self.prompt_check()
                elif self.phase in previous:
                    self.go(previous[self.phase])
            case "undo":
                if self.phase == "CORNERS" and self.clicks:
                    self.clicks.pop()
                    self.prompt_corner()
            case "accept":
                if self.phase == "CHECK" and self.maze:
                    self.go("DONE")
            case "recalibrate":
                self.go("CORNERS")
            case "start_over":
                self.clear_floor()
                self.go("AIM")
            case "clear_floor_end":
                if self.floor_end_y is not None:
                    self.floor_end_y = None
                    self.log.emit("floor end cleared")
                    self.build_maze()
            case "maze":
                self.select_maze(args.get("id"))
            case "new_maze":
                ids = [item.id for item in self.bank]
                self.select_maze(ids[(ids.index(self.maze_id) + 1) % len(ids)])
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
            if self.phase in ("CORNERS", "CHECK", "DONE"):   # the floor moved in the picture
                self.log.emit("The camera moved, so the floor has to be clicked again", "warn")
                self.go("CORNERS")
        if new != wanted:
            self.log.emit(f"pitch limit reached (±{config.PITCH_LIMIT}°)", "warn")

    def select_maze(self, maze_id):
        """Use bank maze maze_id (drawn at once if the floor is known)."""
        try:
            maze_id = int(maze_id)
        except (TypeError, ValueError):
            maze_id = None
        if maze_id not in [item.id for item in self.bank]:
            self.log.emit(f"There is no maze {maze_id!r}: pick one of {[item.id for item in self.bank]}", "warn")
            return
        self.maze_id = maze_id
        self.log.emit(f"maze {maze_id} selected")
        if self.floor is not None and self.phase in ("CHECK", "DONE"):
            self.build_maze()

    # ---- the maze on the floor ----
    def current_maze(self):
        return next(item for item in self.bank if item.id == self.maze_id)

    def ready_text(self):
        item = self.current_maze()
        return f"Ready: maze {item.id} ({item.cols} × {item.rows}, cells {item.cell_mm / 10:.1f} cm)"

    def prompt_check(self):
        item = self.current_maze()
        if self.maze is None:
            self.set_prompt(f"Maze {item.id} doesn't fit in view beyond the marker: move the marker nearer the "
                            "camera, or aim the camera so more floor is in view, then recalibrate", "warn")
        else:
            self.set_prompt(f"Maze {item.id} ({item.cols} × {item.rows}, cells {item.cell_mm / 10:.1f} cm) lies just "
                            "beyond the marker. Does it look right? For the first trial, put the Sphero on the "
                            "gap in the far wall; each trial after that starts where the last one finished")

    def build_maze(self):
        item = self.current_maze()
        self.layout = self.floor.place_maze(item.cols, item.rows, item.cell_mm, item.entrance_col, self.rect_mm[1],
                                            config.MAZE_GAP_MM, self.frame_w, self.frame_h, self.floor_end_y)
        if self.layout is None:
            self.maze, self.segments = None, []
            if self.phase == "DONE":
                self.phase = "CHECK"
        else:
            self.maze = item.maze()
            self.segments = self.wall_segments()
            self.log.emit(f"maze {item.id}: {item.cols}x{item.rows}, cell {item.cell_mm:.1f} mm")
        if self.phase == "DONE":
            self.prompt = self.ready_text()
        else:
            self.prompt_check()

    def wall_segments(self):
        """Every wall as [x1, y1, x2, y2, thickness] in frame pixels: near walls thick, far walls thin."""
        cols, rows, cell = self.layout.cols, self.layout.rows, self.layout.cell_mm
        x0, y0 = self.layout.origin
        depth = rows * cell

        def ground(c, r):                 # grid corner -> floor mm; row 0 is the far side
            return (x0 + c * cell, y0 + depth - r * cell)

        ends = [(ground(c, r), ground(c + 1, r)) for r, row in enumerate(self.maze.h)
                for c, wall in enumerate(row) if wall]
        ends += [(ground(c, r), ground(c, r + 1)) for r, row in enumerate(self.maze.v)
                 for c, wall in enumerate(row) if wall]
        ends = np.array(ends, np.float64)                       # (N, 2 ends, 2)
        px, _ = self.floor.project(ends.reshape(-1, 2))
        mids = ends.mean(axis=1)
        p0, _ = self.floor.project(mids)
        p1, _ = self.floor.project(mids + [cell / 4, 0])
        px_per_mm = np.linalg.norm(p1 - p0, axis=1) / (cell / 4)
        thick = np.maximum(2, np.round(config.WALL_FRAC * cell * px_per_mm))
        px = px.reshape(-1, 4)
        return [[round(float(v), 1) for v in px[i]] + [int(thick[i])] for i in range(len(px))]
