"""The wall rule. The Sphero is in one maze cell at a time, can only change cells through an open side, and is stopped before a wall."""
import math

from . import config

NORMALS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}   # screen pixels, y down
STEPS = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}     # (row, col)


def cell_of(box, x, y):
    """The (row, col) at a screen point. Cells outside the maze exist too, and have no walls between them."""
    return math.floor((y - box.y0) / box.cell), math.floor((x - box.x0) / box.cell)


def has_wall(maze, cell, side):
    r, c = cell
    if side in ("up", "down"):
        i = r if side == "up" else r + 1
        return 0 <= i <= maze.rows and 0 <= c < maze.cols and maze.h[i][c]
    j = c if side == "left" else c + 1
    return 0 <= r < maze.rows and 0 <= j <= maze.cols and maze.v[r][j]


def next_cell(maze, box, cell, x, y):
    """The Sphero's cell once the camera sees it at (x, y)."""
    seen = cell_of(box, x, y)
    if cell is None or seen == cell:
        return seen
    dr, dc = seen[0] - cell[0], seen[1] - cell[1]
    if abs(dr) > 1 or abs(dc) > 1:                      # a jump while tracked is a glitch; losing it resets the cell
        return cell
    sides = [s for s, (sr, sc) in STEPS.items() if (sr and sr == dr) or (sc and sc == dc)]

    def through(start, side):
        return not has_wall(maze, start, side)

    def step(start, side):
        return start[0] + STEPS[side][0], start[1] + STEPS[side][1]
    if len(sides) == 1:
        return seen if through(cell, sides[0]) else cell
    a, b = sides                                         # diagonal: only right at the corner, with a route around it open
    corner = (box.x0 + max(cell[1], seen[1]) * box.cell, box.y0 + max(cell[0], seen[0]) * box.cell)
    at_corner = math.dist((x, y), corner) < box.cell / 4
    if at_corner and ((through(cell, a) and through(step(cell, a), b)) or (through(cell, b) and through(step(cell, b), a))):
        return seen
    return cell


def walls_ahead(maze, box, cell, x, y, vel):
    """(normal, gap) for each of the cell's walls the Sphero is too close to. Moving toward a wall makes it stop sooner."""
    r, c = cell
    left, top = box.x0 + c * box.cell, box.y0 + r * box.cell
    gaps = {"up": y - top, "down": top + box.cell - y, "left": x - left, "right": left + box.cell - x}
    base = config.SPHERO_FRAC * box.cell + config.WALL_FRAC * box.cell / 2 + config.STOP_MARGIN_PX
    near = []
    for side, gap in gaps.items():
        n = NORMALS[side]
        toward = max(0.0, vel[0] * n[0] + vel[1] * n[1])     # px/s toward this wall
        if gap < base + toward * config.STOP_DELAY_S and has_wall(maze, cell, side):
            near.append((n, gap))
    return near


def block(heading, speed, near, vel):
    """Remove the part of the drive that points into a wall."""
    if heading is None or not speed:
        return heading, speed, 0.0
    dx, dy = math.sin(math.radians(heading)), -math.cos(math.radians(heading))   # screen y points down
    push = 0.0
    for (nx, ny), gap in near:
        into = dx * nx + dy * ny
        rolling_in = vel[0] * nx + vel[1] * ny > config.ROLLING_IN_PX_S
        if (rolling_in or gap < 0) and into > -0.5:
            return None, 0, max(push, into)
        if into > 0:
            push = max(push, into)
            dx, dy = dx - into * nx, dy - into * ny
    if math.hypot(dx, dy) < 0.3:                         # almost straight into the wall
        return None, 0, push
    return round(math.degrees(math.atan2(dx, -dy))) % 360, speed, push
