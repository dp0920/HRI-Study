# head (Reachy only)
PITCH = 26
PITCH_STEP = 2
PITCH_LIMIT = 35
HEAD_X_MM = -3

# maze sizing
MAZE_FRAC = 0.8
WALL_FRAC = 0.06               # wall thickness as a fraction of the cell width
SPHERO_FRAC = 0.3
STOP_MARGIN_PX = 10
STOP_DELAY_S = 0.3
ROLLING_IN_PX_S = 30

# I/O
DEFAULT_PORT = 8765
DAEMON_STATUS_URL = "http://localhost:8000/api/daemon/status"
SNAPSHOT_PATH = "snapshot.png"
STREAM_FPS = 20
JPEG_QUALITY = 80
STREAM_GAMMA = 1.6             # video brightness on the page only
STREAM_CONTRAST = 1.2
STREAM_SATURATION = 1.4
LOG_HISTORY = 200

# driving with the game controller's left stick
DRIVE_DEADZONE = 0.15
DRIVE_MIN_SPEED = 22
DRIVE_MAX_SPEED = 35
AIM_SPEED = 55
AIM_SECONDS = 0.7
AIM_SETTLE_S = 0.6
AIM_MIN_PX = 20
AIM_GAIN = 0.5
DRIVE_TIMEOUT_S = 0.5

# finding the Sphero in the video
TRACK_LED_RGB = (255, 0, 0)
TRACK_HUE = (170, 10)
TRACK_DARKEN = 2.0
TRACK_FPS = 15
TRACK_LOST_S = 0.5
TRACK_SMOOTHING = 0.5

# the study
CONDITIONS = ("haptic", "audio", "baseline")
TRIAL_SECONDS = 60
LOG_DIR = "logs"               # one CSV per participant
POS_LOG_HZ = 5
RUMBLE_MS = 250
RUMBLE_STRENGTH = 0.8
BEEP_COUNT = 3                 # audio: a few quick beeps, like a car reversing
BEEP_MS = 110                  # length of each
BEEP_GAP_MS = 70               # silence between them
BEEP_HZ = 1000
BEEP_VOLUME = 0.3              # 0-1
AUDIO_FROM_REACHY = True       # play it on the Reachy (--backend reachy); otherwise, or if that fails, the laptop
