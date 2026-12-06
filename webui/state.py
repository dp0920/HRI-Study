"""The maze on the video and the head tilt, with no I/O. The maze is a fixed flat square, so every passage is the same width on screen."""
from . import config
from .maze import Box, clamp, load_bank

PROMPT_AIM_HEAD = "Tilt the head until the Sphero and the maze area are in view"
PROMPT_AIM_HAND = "Point the camera so the Sphero and the maze area are in view"


class AppState:
    def __init__(self, frame_size, head, log, pitch=config.PITCH, bank=None, maze_id=None):
        self.frame_w, self.frame_h = frame_size
        self.head = head
        self.log = log
        self.pitch = clamp(pitch, -config.PITCH_LIMIT, config.PITCH_LIMIT)
        self.bank = load_bank() if bank is None else bank
        self.maze_id = self.bank[0].maze_id if maze_id is None else maze_id
        if self.maze_id not in self.maze_ids():
            raise ValueError(f"there is no maze {self.maze_id} in the bank")
        self.maze = self.box = None
        self.segments = []
        self.prompt = PROMPT_AIM_HEAD if self.head else PROMPT_AIM_HAND
        self.build_maze()

    def maze_ids(self):
        return [item.maze_id for item in self.bank]

    def start(self):
        if self.head:
            self.head.set_pitch(self.pitch)
            self.log.emit(f"pitch = {self.pitch}")
        self.log.emit(self.prompt, "prompt")

    def to_dict(self):
        return {
            "frame": {"width": self.frame_w, "height": self.frame_h},
            "has_head": self.head is not None,
            "bank": {"ids": self.maze_ids(), "id": self.maze_id},
            "maze": self.maze.to_dict() | {"segments": self.segments},
            "prompt": self.prompt,
        }

    def handle_command(self, name, args=None):
        args = args or {}
        match name:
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
            self.log.emit("This camera has no head to tilt: move it by hand", "warn")
            return
        wanted = self.pitch + delta
        new = clamp(wanted, -config.PITCH_LIMIT, config.PITCH_LIMIT)
        if new != self.pitch:
            self.pitch = new
            self.head.set_pitch(new)
            self.log.emit(f"pitch = {new}")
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
        self.build_maze()

    def build_maze(self):
        """Place the current maze as a square in the middle of the video."""
        self.maze = next(item for item in self.bank if item.maze_id == self.maze_id)
        side = config.MAZE_FRAC * self.frame_h
        cell = side / max(self.maze.cols, self.maze.rows)
        self.box = Box((self.frame_w - cell * self.maze.cols) / 2, (self.frame_h - cell * self.maze.rows) / 2, cell)
        self.segments = self.wall_segments()

    def wall_segments(self):
        """Every wall as [x1, y1, x2, y2, thickness] in frame pixels; row 0 is the top."""
        x0, y0, cell = self.box.x0, self.box.y0, self.box.cell
        thick = max(2, round(config.WALL_FRAC * cell))
        corner = lambda c, r: [round(x0 + c * cell, 1), round(y0 + r * cell, 1)]
        segs = [corner(c, r) + corner(c + 1, r) + [thick] for r, row in enumerate(self.maze.h)
                for c, wall in enumerate(row) if wall]
        segs += [corner(c, r) + corner(c, r + 1) + [thick] for r, row in enumerate(self.maze.v)
                 for c, wall in enumerate(row) if wall]
        return segs
