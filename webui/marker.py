"""Finds the ArUco marker (4x4 dictionary, id 0) used as the floor reference."""
import cv2
import numpy as np

DICTIONARY = cv2.aruco.DICT_4X4_50
MARKER_ID = 0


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
