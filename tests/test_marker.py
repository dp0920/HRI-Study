import math
import struct

import cv2
import numpy as np
import pytest

from webui import config, marker
from webui.backends import FakeFrameSource, FakeHeadDriver
from webui.log import LogBus
from webui.state import AppState
from floor import FloorPlane           # src/reachy/floor.py (on the path once webui is imported)

FW, FH = 1920, 1080


def camera_homography(pitch_deg=26, height=610, f=1000):
    """True ground (mm: x right, y away) -> image px for a camera with no roll."""
    t = math.radians(pitch_deg)
    s, c = math.sin(t), math.cos(t)
    cx, cy = FW / 2, FH / 2
    return np.array([[f, cx * c, cx * s * height],
                     [0, f * -s + cy * c, f * c * height + cy * s * height],
                     [0, c, s * height]], np.float64)


def frame_with_marker(side_mm=config.MARKER_MM, y_mm=900, turn_deg=0.0, x_mm=0.0):
    """A grey frame with the marker lying flat y_mm out, turned on the floor by turn_deg, as the true
    camera sees it. Returns (frame, the marker's true ground corners in marker order)."""
    px = 400
    img = np.full((px + 120, px + 120), 255, np.uint8)               # white margin around it
    img[60:60 + px, 60:60 + px] = cv2.aruco.generateImageMarker(
        cv2.aruco.getPredefinedDictionary(marker.DICTIONARY), marker.MARKER_ID, px)
    mm = side_mm / px                                                  # mm per marker pixel
    t = math.radians(turn_deg)
    turn = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    centre = np.array([x_mm, y_mm + side_mm / 2])

    def ground(u, v):                                                  # marker pixel -> floor mm
        local = np.array([(u - 60 - px / 2) * mm, (px / 2 - (v - 60)) * mm])
        return centre + turn @ local

    src = np.float32([[0, 0], [img.shape[1], 0], [img.shape[1], img.shape[0]], [0, img.shape[0]]])
    g = [ground(u, v) for u, v in src]
    H = camera_homography()
    dst = np.float32([(H @ [x, y, 1])[:2] / (H @ [x, y, 1])[2] for x, y in g])
    M = cv2.getPerspectiveTransform(src, dst)
    frame = np.full((FH, FW, 3), 120, np.uint8)
    warped = cv2.warpPerspective(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), M, (FW, FH))
    mask = cv2.warpPerspective(np.full(img.shape, 255, np.uint8), M, (FW, FH))
    frame[mask > 0] = warped[mask > 0]
    return frame, [ground(60, 60), ground(60 + px, 60), ground(60 + px, 60 + px), ground(60, 60 + px)]


def test_detects_the_marker_and_returns_its_corners_in_marker_order():
    frame, _ = frame_with_marker()
    corners = marker.detect(frame)
    assert corners.shape == (4, 2)
    tl, tr, br, bl = corners
    assert tl[0] < tr[0] and bl[0] < br[0] and tl[1] < bl[1] and tr[1] < br[1]   # upright in the picture


def test_a_frame_without_the_marker_gives_none():
    assert marker.detect(np.full((FH, FW, 3), 120, np.uint8)) is None


def test_a_different_marker_id_is_ignored():
    d = cv2.aruco.getPredefinedDictionary(marker.DICTIONARY)
    frame = np.full((FH, FW, 3), 255, np.uint8)
    other = cv2.cvtColor(cv2.aruco.generateImageMarker(d, 7, 300), cv2.COLOR_GRAY2BGR)
    frame[300:600, 300:600] = other
    assert marker.detect(frame) is None


@pytest.mark.parametrize("turn_deg", [0, 7, -20, 90])
def test_floor_from_the_marker_matches_the_true_floor(turn_deg):
    """A 250 mm marker (tabloid paper): a 180 mm one on letter paper is a smaller reference and leaves
    the horizon less certain."""
    frame, true_corners = frame_with_marker(side_mm=250, turn_deg=turn_deg)
    floor = FloorPlane.from_marker(marker.detect(frame), 250, frame_size=(FW, FH))
    assert floor is not None
    # distances on the floor are right: the marker's side comes out as 250 mm
    a, b = (floor.to_ground(p) for p in marker.detect(frame)[:2])
    assert math.dist(a, b) == pytest.approx(250, rel=0.01)
    # and the maze lines come out level however the marker was turned
    layout = floor.layout_maze(FW, FH, 2.5 * config.SPHERO_MM)
    assert layout is not None
    x0, y0 = layout.origin
    w, d = layout.cols * layout.cell_mm, layout.rows * layout.cell_mm
    (nl, nr, fr, fl), _ = floor.project([(x0, y0), (x0 + w, y0), (x0 + w, y0 + d), (x0, y0 + d)])
    assert abs(nl[1] - nr[1]) < 0.01 and abs(fl[1] - fr[1]) < 0.01   # the camera fit levels it exactly
    assert nr[0] > nl[0] and fl[1] < nl[1]


def test_a_bad_marker_gives_no_floor():
    assert FloorPlane.from_marker([[0, 0], [1, 1]], 180) is None
    assert FloorPlane.from_marker([[0, 0], [1, 0], [1, 1], [0, 1]], 0) is None


def test_the_print_sheet_is_a_letter_page_with_the_marker_at_the_right_size():
    page = marker.print_sheet(180, dpi=300)
    assert page.shape == (3300, 2550)
    corners = marker.detect(cv2.cvtColor(page, cv2.COLOR_GRAY2BGR))
    side_px = np.linalg.norm(corners[1] - corners[0])
    assert side_px / 300 * 25.4 == pytest.approx(180, abs=0.5)
    with pytest.raises(ValueError):
        marker.print_sheet(250)


def test_bigger_pages_hold_bigger_markers():
    assert marker.print_sheet(250, page="tabloid").shape == (5100, 3300)
    assert marker.print_sheet(190, page="a4").shape[1] == round(8.27 * 300)
    with pytest.raises(ValueError):
        marker.print_sheet(260, page="tabloid")


def test_the_png_carries_its_print_resolution(tmp_path):
    path = tmp_path / "m.png"
    marker.save_png(path, marker.print_sheet(180))
    data = path.read_bytes()
    i = data.index(b"pHYs")
    per_metre_x, per_metre_y, unit = struct.unpack(">IIB", data[i + 4:i + 13])
    assert unit == 1 and per_metre_x == per_metre_y == round(300 / 0.0254)
    assert cv2.imread(str(path), cv2.IMREAD_GRAYSCALE).shape == (3300, 2550)


# ---- through the page's steps ----

def make_app():
    frames = FakeFrameSource(FW, FH)
    app = AppState(frames.size(), FakeHeadDriver(), LogBus(), pitch=26)
    app.start()
    return app, frames


def to_marker_corners(app):
    app.handle_command("next")


def test_the_marker_is_a_square_of_the_configured_size_and_waits_for_detection():
    app, _ = make_app()
    to_marker_corners(app)
    assert app.rect_mm == (config.MARKER_MM, config.MARKER_MM) and app.phase == "CORNERS"
    assert "Detect marker" in app.prompt


def test_detecting_the_marker_builds_the_floor_and_shows_the_maze():
    app, _ = make_app()
    to_marker_corners(app)
    frame, _ = frame_with_marker()
    assert app.set_marker(marker.detect(frame))
    assert app.phase == "CHECK" and app.floor is not None and app.maze is not None


def test_no_marker_in_view_says_so_and_stays():
    app, _ = make_app()
    to_marker_corners(app)
    app.set_marker(None)
    assert app.phase == "CORNERS" and app.floor is None and "No ArUco marker found" in app.prompt
