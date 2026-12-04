# head (Reachy only)
PITCH = 26
PITCH_STEP = 2
PITCH_LIMIT = 35
HEAD_X_MM = -3

# maze sizing
SPHERO_MM = 73                 # BOLT diameter
STUDY_CELL_IN_SPHEROS = 3.5     # cell width of the study's mazes, in Sphero diameters (the walls are fixed, see
                                # maze_bank.py). 3.5 = 255.5 mm: ~83 mm free either side of the Sphero (2.5 left ~49).
                                # The whole 6 x 6 maze is 6x this wide and deep: lower it if it doesn't fit in view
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
AIM_TRACK = True               # keep the aim right while driving: compare each heading with the way the camera
                               # sees the Sphero roll, and turn the aim by part of the difference (see Study)
AIM_TRACK_MM = 60              # judge a heading once the Sphero has rolled this far on it...
AIM_TRACK_SETTLE_S = 0.3       # ...counting from this long after the heading changed (it turns first)...
AIM_TRACK_MAX_S = 1.5          # ...and within this long (slower than that: too little movement to judge)
AIM_TRACK_GAIN = 0.5           # share of each measured error that is corrected (less: steadier, slower)
MM_PER_S_PER_SPEED = 7.0       # floor speed (mm/s) per unit of Sphero speed. Measure it on your floor:
                               # full stick for 1 s, measure the distance in mm, divide by DRIVE_MAX_SPEED.
                               # The logs showed 250-290 mm/s at full stick (35), so about 7-8

# finding the Sphero in the video; see webui/tracker.py
TRACK_LED_RGB = (255, 0, 255)  # the Sphero's light while it is tracked: bright magenta. Pick a colour
                               # nothing else in the picture has (the carpet and walls here are grey)
TRACK_HUE = (118, 160)         # the colours the tracker accepts (OpenCV hue, 0-179). The BOLT's magenta light
                               # reaches this camera as violet (hue ~127): measure yours (see README) if it is not found
TRACK_FPS = 15                 # study loop rate: find the Sphero, check the walls, log
TRACK_LOST_S = 0.5             # forget the Sphero's position if it isn't seen for this long
TRACK_SMOOTHING = 0.5          # 0-1: weight of the newest detection in the smoothed position

# keeping the Sphero out of the drawn walls; see webui/walls.py
WALL_REACTION_S = 0.7          # how far ahead (s) the wall rule looks, and how long it allows to stop: camera and
                               # Bluetooth delay plus braking. Measured: after a stop from full speed it still went
                               # 150-215 mm in ~0.8 s. Raise it if it still overshoots walls, lower it if it stops early
WALL_MARGIN_MM = 15            # where it stops: this far beyond touching (the Sphero's radius plus half the drawn wall).
                               # Bigger: fewer touches, but narrower passages (255 mm cells leave +/-(84 - this) mm of room)
VELOCITY_SMOOTHING = 0.5       # 0-1: weight of the newest camera measurement in the Sphero's measured velocity
SLIDE_MIN_SPEED = 25           # sliding along a wall or round its end is sent at least this fast: measured, the
                               # Sphero barely moves below ~25 here (6-37 mm/s), so slower slides left it stuck
WALL_JUMP_MM = 80              # a fix this far from the last one is a jump (picked up, or found again), not rolling:
                               # at full speed it rolls ~20 mm between fixes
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
