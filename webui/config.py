# head (Reachy only)
PITCH = 26
PITCH_STEP = 2
PITCH_LIMIT = 35
HEAD_X_MM = -3

# maze sizing
SPHERO_MM = 73                 # BOLT diameter
STUDY_CELL_IN_SPHEROS = 3.5    # cell width in Sphero diameters, lower it if the maze doesn't fit
WALL_FRAC = 0.06               # wall thickness as a fraction of the cell width
MAZE_GAP_MM = 0                # gap between the marker's far edge and the maze

MARKER_MM = 123                # the maze's scale comes from this

# I/O
DEFAULT_PORT = 8765
DAEMON_STATUS_URL = "http://localhost:8000/api/daemon/status"
SNAPSHOT_PATH = "snapshot.png"
STREAM_FPS = 20
JPEG_QUALITY = 80
STREAM_GAMMA = 0.8             # video brightness on the page only
LOG_HISTORY = 200

# driving with the game controller's left stick
DRIVE_DEADZONE = 0.15
DRIVE_MIN_SPEED = 22
DRIVE_MAX_SPEED = 35
AIM_SPEED = 55
AIM_SECONDS = 0.7
AIM_SETTLE_S = 0.6
AIM_MIN_MM = 30         
DRIVE_TIMEOUT_S = 0.5  
MM_PER_S_PER_SPEED = 7.0

# finding the Sphero in the video
TRACK_LED_RGB = (255, 0, 255)
TRACK_HUE = (118, 160)
TRACK_DARKEN = 2.0
TRACK_FPS = 15
TRACK_LOST_S = 0.5
TRACK_SMOOTHING = 0.5

# keeping the Sphero out of the walls
WALL_REACTION_S = 0.7
WALL_MARGIN_MM = 15
VELOCITY_SMOOTHING = 0.5
SLIDE_MIN_SPEED = 25
WALL_JUMP_MM = 80
WARN_REFRACTORY_S = 0.75
BUMP_RELEASE_MM = 5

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
