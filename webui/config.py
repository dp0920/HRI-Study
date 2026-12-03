# head (Reachy only)
PITCH = 26
PITCH_STEP = 2
PITCH_LIMIT = 35
HEAD_X_MM = -3

# maze sizing
SPHERO_MM = 73                 # BOLT diameter
STUDY_CELL_IN_SPHEROS = 2.5     # cell width of the study's mazes, in Sphero diameters (see maze_bank.py)
WALL_FRAC = 0.06               # wall thickness as a fraction of the cell width
MAZE_GAP_MM = 80                # the study's maze lies this far beyond the marker's far edge

# the reference on the floor: the black square of a printed or displayed ArUco marker (4x4, id 0)
MARKER_MM = 123                # its side, measured; the maze's scale in mm comes from this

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
DRIVE_MIN_SPEED = 22           # Sphero speed just outside the dead zone (it barely moves below ~40-60)
DRIVE_MAX_SPEED = 35           # Sphero speed with the stick pushed all the way: the speed limit (255 is its top speed)
AIM_SPEED = 55                 # "Aim Sphero": roll forward at this speed...
AIM_SECONDS = 0.7              # ...for this long, and see which way the camera says it went
AIM_SETTLE_S = 0.6             # then wait this long for it to stop and the camera to catch up
AIM_MIN_MM = 30                # it must have moved at least this far, or the measurement is noise
DRIVE_TIMEOUT_S = 0.5          # stop the Sphero if the page sends no stick position for this long
MM_PER_S_PER_SPEED = 5.0       # floor speed (mm/s) per unit of Sphero speed. Measure it on your floor:
                               # full stick for 1 s, measure the distance in mm, divide by DRIVE_MAX_SPEED

# finding the Sphero in the video; see webui/tracker.py
TRACK_LED_RGB = (255, 0, 255)  # the Sphero's light while it is tracked: bright magenta. Pick a colour
                               # nothing else in the picture has (the carpet and walls here are grey)
TRACK_HUE = (118, 160)         # the colours the tracker accepts (OpenCV hue, 0-179). The BOLT's magenta light
                               # reaches this camera as violet (hue ~127): measure yours (see README) if it is not found
TRACK_FPS = 15                 # study loop rate: find the Sphero, check the walls, log
TRACK_LOST_S = 0.5             # forget the Sphero's position if it isn't seen for this long
TRACK_SMOOTHING = 0.5          # 0-1: weight of the newest detection in the smoothed position

# warning-only control barrier function on the maze walls; see webui/cbf.py
CBF_ALPHA = 1.5                # 1/s: warn when the Sphero would reach a wall in less than about 1/alpha s
HIT_SPEED_FACTOR = 0.3         # while the stick would run the Sphero into a wall, send this share of its speed:
                               # 1 = never reduce, 0 = stop. Every condition, baseline included. The Sphero barely moves
                               # below speed ~40, so with the speeds below, 0.3 is close to stopping
ESCAPE_CONE_DEG = 60           # while the Sphero overlaps a wall, only stick directions within this many degrees
                               # of straight away from it move it; any other stick position stops it
CBF_MARGIN_MM = 15             # clearance kept beyond the Sphero's radius and half the drawn wall
WARN_REFRACTORY_S = 0.75       # at most one warning per this many seconds
BUMP_RELEASE_MM = 5            # a bump ends once the Sphero is this far clear of the wall (no double counts)

# the study; see webui/study.py
CONDITIONS = ("haptic", "visual", "baseline")
FIRST_CONDITION = "baseline"    # every participant starts with no warning, to see how they do unaided
AUTO = "auto"                   # the page's choice that follows each participant's plan (see study.plan)
STUDY_SEED = "cs133"            # plans are shuffled from this and the participant ID: change it, change every plan
TRIAL_SECONDS = 60
LOG_DIR = "logs"               # one CSV per participant: logs/<participant>.csv
POS_LOG_HZ = 5                 # how often the Sphero's position is written to the log during a trial
RUMBLE_MS = 250                # haptic: controller vibration
RUMBLE_STRENGTH = 0.8          # 0-1, both motors
ANTENNA_DEG = 20               # visual: antenna swing, +/- degrees, one swing of about 1 s
