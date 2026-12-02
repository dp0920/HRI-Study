"""The ArUco marker used as the floor reference instead of a sheet of paper, and the printable page.

Print the page (`python -m webui.marker`), tape it flat on the floor and measure the black square
with a ruler. The camera finds the square's four corners to a fraction of a pixel, which beats
clicking them by hand, and the square's size is the only thing to enter.

    python -m webui.marker [OUT.png] [--size-mm 180] [--page letter|a4|tabloid|a3]

A bigger marker gives a more accurate floor: a small reference makes the horizon estimate shaky.
Letter or A4 holds about 190 mm; tabloid (11 x 17 in) or A3 holds about 255 mm.
"""
import argparse
import struct
import sys
import zlib

import cv2
import numpy as np

from . import config

DICTIONARY = cv2.aruco.DICT_4X4_50
MARKER_ID = 0
PAGES_IN = {"letter": (8.5, 11.0), "a4": (8.27, 11.69), "tabloid": (11.0, 17.0), "a3": (11.69, 16.54)}
BORDER_MM = 10               # the least white left around the marker


def detect(frame):
    """The marker's 4 corners in a BGR frame -> array (4, 2) in the marker's own order (top-left,
    top-right, bottom-right, bottom-left of the printed marker), or None if marker MARKER_ID is
    not seen."""
    params = cv2.aruco.DetectorParameters()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(DICTIONARY), params)
    corners, ids, _ = detector.detectMarkers(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
    if ids is None:
        return None
    for quad, marker_id in zip(corners, ids.ravel()):
        if int(marker_id) == MARKER_ID:
            return quad.reshape(4, 2).astype(np.float64)
    return None


def print_sheet(size_mm=config.MARKER_MM, dpi=300, page="letter"):
    """A white page with the marker in the middle: its black square is size_mm wide when the page is
    printed at 100% ("actual size", not "fit to page"). Returns a grey image."""
    page_w, page_h = (round(v * dpi) for v in PAGES_IN[page])
    side = round(size_mm / 25.4 * dpi)
    if side + 2 * round(BORDER_MM / 25.4 * dpi) > page_w:
        raise ValueError(f"{size_mm:g} mm does not fit on a {page} page with a white border")
    marker = cv2.aruco.generateImageMarker(cv2.aruco.getPredefinedDictionary(DICTIONARY), MARKER_ID, side)
    page = np.full((page_h, page_w), 255, np.uint8)
    x, y = (page_w - side) // 2, (page_h - side) // 2
    page[y:y + side, x:x + side] = marker
    return page


def save_png(path, image, dpi=300):
    """Write the PNG with its print resolution (pixels per metre), so it prints at the right size."""
    ok, buf = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("could not encode the PNG")
    data = buf.tobytes()
    per_metre = round(dpi / 0.0254)
    chunk = b"pHYs" + struct.pack(">IIB", per_metre, per_metre, 1)
    phys = struct.pack(">I", 9) + chunk + struct.pack(">I", zlib.crc32(chunk))
    end_of_ihdr = 8 + 4 + 4 + 13 + 4                       # signature + IHDR chunk
    with open(path, "wb") as f:
        f.write(data[:end_of_ihdr] + phys + data[end_of_ihdr:])


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("out", nargs="?", default="aruco_marker.png")
    p.add_argument("--size-mm", type=float, default=config.MARKER_MM, help="side of the black square")
    p.add_argument("--page", choices=sorted(PAGES_IN), default="letter")
    args = p.parse_args()
    save_png(args.out, print_sheet(args.size_mm, page=args.page))
    print(f"wrote {args.out}: print it on {args.page} paper at 100% (not 'fit to page'), tape it flat, "
          f"then measure the black square with a ruler. Aimed at {args.size_mm:g} mm.")


if __name__ == "__main__":
    sys.exit(main())
