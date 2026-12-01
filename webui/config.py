# head (Reachy only)
PITCH = 26
PITCH_STEP = 2
PITCH_LIMIT = 35
HEAD_X_MM = -3

# maze sizing
SPHERO_MM = 73                 # BOLT diameter
CELL_IN_SPHEROS = 2.5
STUDY_CELL_IN_SPHEROS = 1.5
K_MIN = 1.5
K_MAX = 4.0
K_STEP = 0.25
WALL_FRAC = 0.06               # wall thickness as a fraction of the cell width

# floor rectangle you click during calibration (mm). Bigger is more accurate.
REF_W_MM = 600                 # left-right, as the camera sees it
REF_D_MM = 400                 # away from the camera
REF_MIN_MM = 100
REF_MAX_MM = 5000
REF_PRESETS = {                # offered as buttons in the page: name -> (left-right, away)
    "Poster 600 × 400": (600, 400),
    "US Letter": (279.4, 215.9),
    "A4": (297, 210),
}

# Sphero test roll
SPHERO_TEST_SPEED = 100
SPHERO_TEST_SECONDS = 1.0

# I/O
DEFAULT_PORT = 8765
DAEMON_STATUS_URL = "http://localhost:8000/api/daemon/status"
SCREENSHOT_DIR = "screenshots"
SNAPSHOT_PATH = "snapshot.png"
STREAM_FPS = 20
JPEG_QUALITY = 80
LOG_HISTORY = 200

# driving with the game controller (left stick); see webui/drive.py
DRIVE_DEADZONE = 0.15          # stick tilt below this stops the Sphero
DRIVE_MIN_SPEED = 50           # Sphero speed just outside the dead zone (it barely moves below ~40-60)
DRIVE_MAX_SPEED = 100          # Sphero speed with the stick pushed all the way
DRIVE_TIMEOUT_S = 0.5          # stop the Sphero if the page sends no stick position for this long
MM_PER_S_PER_SPEED = 5.0       # floor speed (mm/s) per unit of Sphero speed. Measure it on your floor:
                               # full stick for 1 s, measure the distance in mm, divide by DRIVE_MAX_SPEED

# finding the Sphero in the video; see webui/tracker.py
TRACK_FPS = 15                 # study loop rate: find the Sphero, check the walls, log
TRACK_LOST_S = 0.5             # forget the Sphero's position if it isn't seen for this long
TRACK_SMOOTHING = 0.5          # 0-1: weight of the newest detection in the smoothed position

# warning-only control barrier function on the maze walls; see webui/cbf.py
CBF_ALPHA = 2.0                # 1/s: warn when the Sphero would reach a wall in less than about 1/alpha s
CBF_MARGIN_MM = 10             # clearance kept beyond the Sphero's radius and half the drawn wall
WARN_REFRACTORY_S = 0.75       # at most one warning per this many seconds
BUMP_RELEASE_MM = 5            # a bump ends once the Sphero is this far clear of the wall (no double counts)

# the study; see webui/study.py
CONDITIONS = ("haptic", "audio", "visual", "baseline")
TRIAL_SECONDS = 60
LOG_DIR = "logs"               # one CSV per participant: logs/<participant>.csv
POS_LOG_HZ = 5                 # how often the Sphero's position is written to the log during a trial
RUMBLE_MS = 250                # haptic: controller vibration
RUMBLE_STRENGTH = 0.8          # 0-1, both motors
BEEP_HZ = 880                  # audio: beep from the laptop
BEEP_MS = 150
ANTENNA_DEG = 20               # visual: antenna swing, +/- degrees, one swing of about 1 s
