# Maze Research: AR maze for a Sphero BOLT

A camera looks down at the floor and the program overlays a randomly generated maze on the live
video, lying on the floor in perspective. The camera is an iPhone (plugged in by USB cable) or a
Reachy Mini's head camera. Each maze cell is a fixed multiple of a Sphero BOLT's width, and the
sphero is controlled over Bluetooth LE.

## Hardware

- A camera: an iPhone on a USB cable (Route A), or a Reachy Mini Lite connected over USB (Route B).
  Another phone or a webcam also works (see Route A).
- A Sphero BOLT (this project's is `SB-C4A8`; pass `--name SB-XXXX` for another, e.g. `python main.py sphero --name SB-69F1`)
- A computer with Bluetooth LE. Developed on macOS; the iPhone-by-cable camera and `uvc-util` are
  macOS-only (see "macOS notes and fixes").
- A smooth, hard, light-colored floor or table. **Carpet does not work**: the BOLT will not roll on it
  and the green lines are hard to see.

## Files

| File | What it does |
|---|---|
| `main.py` | Starts a program: `python main.py iphone`, `reachy` or `sphero` |
| `src/reachy/main.py` | The AR maze program (`--camera` chooses the camera) |
| `src/reachy/maze_ar.py` | The AR maze app: floor calibration, overlay, keys, settings (`MazeARConfig`) |
| `src/reachy/floor.py` | Floor geometry: calibration, horizon, fitting and drawing the maze in perspective |
| `src/reachy/maze.py` | Random maze generation |
| `src/reachy/camera.py` | The `Camera` base class (and `Head`, for a tiltable camera), the webcam and iPhone cameras, the Reachy exposure helper |
| `src/reachy/robot.py` | The Reachy as a `Camera` and a `Head`. Run it directly to tilt the head and raise the antennas |
| `src/reachy/test.py` | Unit tests that need no hardware (simulated camera, maze, camera classes): `python src/reachy/test.py` |
| `src/sphero/` | Sphero BOLT connection and speed diagnostic |
| `requirements.txt` | Packages for Route A and the Sphero |
| `requirements-reachy.txt` | `requirements.txt` plus the Reachy software, for Route B |

## Setup

Three parts: (1) a Python environment, (2) your camera, Route A **or** Route B, and (3) the play area.

### 1. Create the Python environment

Use Python 3.14 (the versions in the requirements files are pinned for it). In the project folder:

macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

Packages are installed in your camera route below. Run everything from the project folder with the
environment activated (otherwise: `No module named 'cv2'`), or call its Python directly
(`.venv/bin/python main.py iphone`; `.venv\Scripts\python main.py iphone` on Windows).

On macOS, if this fails with a `pyexpat` / `libexpat` error, see "macOS notes and fixes".

### 2. Camera setup: choose one route

| Route | Camera | Install | Start with |
|---|---|---|---|
| **A. iPhone** | An iPhone on a USB cable, or another phone / webcam | `requirements.txt` | `python main.py iphone` |
| **B. Reachy** | The Reachy Mini's head camera | `requirements-reachy.txt` | `python main.py reachy` (daemon running) |

#### Route A: iPhone

No Reachy software, daemon or `uvc-util` is needed.

**A1. Install** (environment activated):

```bash
pip install -r requirements.txt
python -c "import cv2, numpy, spherov2, bleak; print('ok', cv2.__version__)"
```

**A2. Permissions.** Allow your terminal app to use the camera and Bluetooth when asked.

**A3. Connect the phone.** Plug the iPhone into the Mac with a USB cable. It appears as a webcam
through Continuity Camera, which needs iOS 16+ and macOS 13+ with the phone and Mac signed in to the
same Apple ID. Unlock the phone, tap **Trust** if asked, and keep its rear camera uncovered.

`--camera iphone` refuses to start unless the iPhone is connected by cable (a wireless-only phone or
the laptop's webcam is rejected), and is macOS only. Without that check, use `--camera <index>` for
any webcam.

**A4. Mount the phone.** Landscape on a tripod or stand, looking down at the floor: lens about 60 cm
above the floor, tilted down about 25-30°, with the whole play area in view. There is no head to tilt,
so aim the camera by moving the phone. If you move it after calibrating, press `c` and calibrate again.

**A5. Start it:**

```bash
python main.py iphone
```

It prints which camera it picked (`Using <name>'s iPhone Camera (camera index N)`). If the window
shows the wrong view, run `python main.py iphone --list-cameras` and pass the right number with
`--camera N`. To use any other webcam by index:

```bash
python main.py iphone --camera 1
```

If it will not start, the message says what to fix: no iPhone on USB, plugged in but not showing as a
camera, or a camera that would not open (check the camera permission).

Next: "3. The play area".

#### Route B: Reachy Mini

**B1. Install** (environment activated):

```bash
pip install -r requirements-reachy.txt
python -c "import cv2, numpy, spherov2, bleak, reachy_mini; print('ok', cv2.__version__)"
```

**B2. Permissions.** Allow your terminal app to use the camera and Bluetooth when asked.

**B3. Camera exposure helper (`uvc-util`), macOS only.** It turns on auto-exposure priority for the
Reachy camera. Skip it on other systems. Without it the program prints a warning and carries on, but
the image may be darker or noisier.

```bash
cd src/reachy
git clone https://github.com/jtfrey/uvc-util.git
cd uvc-util/src
gcc -o uvc-util -framework IOKit -framework Foundation uvc-util.m UVCController.m UVCType.m UVCValue.m
./uvc-util --list-devices        # should list "Reachy Mini Camera"
```

It must live at `src/reachy/uvc-util/`. Building needs the Xcode command line tools
(`xcode-select --install`).

**B4. Place the Reachy.** At the edge of the play surface, facing it, with its base flat and not
touching the surface. Keep clear space in front of the head so it does not touch the front section
when it tilts. Leave it plugged in.

**B5. Start the daemon.** In its own terminal tab, with the environment activated, and leave it running:

```bash
reachy-mini-daemon
```

Check it: `curl http://localhost:8000/api/daemon/status` should show `"state":"running"`.
(On macOS, if it fails with a `pyexpat` error, see "macOS notes and fixes".)

**B6. Start the program and angle the camera.** In another tab, with the environment activated:

```bash
python main.py reachy
```

1. The head tilts to its starting pitch (default 26°). Positive pitch tilts the camera down.
2. Click the video window so it has keyboard focus. Keys do nothing in the terminal.
3. Tilt with `w` (up) and `s` (down), 2° per press. The terminal prints `pitch = N`. Stop when the
   whole play area and the sphero are in view, with the sphero near the middle of the frame.
4. Stay within about ±35°. Keep `head_x_mm=-3`. If the head droops or presses into the front section,
   lower `pitch` and restart.
5. Write the final pitch into the `pitch` default in `ReachyRobot` (`src/reachy/robot.py`) so the next
   run starts there.

Next: "3. The play area".

### 3. The play area

1. Put the play surface in front of the camera, evenly lit, with no glare.
2. Put the Sphero BOLT on it, inside the camera's view, with a few sphero diameters of free space around it.
3. Lay a rectangle of known size flat on the floor where the maze will go, about 600 x 400 mm (tape
   it out or use poster board), with its sides parallel and perpendicular to the camera's direction.
   Set `ref_w_mm` (left-right) and `ref_d_mm` (away from the camera) in `MazeARConfig`
   (`src/reachy/maze_ar.py`) to its size. See "Floor calibration".
4. Do not move the camera, the surface or the rectangle after calibrating. If anything moves,
   calibrate again (`c`).

## Running

Start the program for your route (`python main.py iphone`, or `python main.py reachy` with the
daemon running), then:

1. Click the video window to focus it. Keys only work in that window, not in the terminal.
2. Calibrate the floor: click the four corners of the rectangle in the order the video prompts:
   **near-left, near-right, far-right, far-left**. Optionally, click where the floor ends (the base of
   the wall) to stop the maze there. See "Floor calibration".
3. The maze appears on the floor, in perspective, as large as fits on the visible floor below the
   horizon. The entrance is the far-left corner and the exit the near-right corner.

| Key | Action |
|---|---|
| `w` / `s` | Reachy only: tilt head up / down (2° per press). Clears the calibration, because the floor moves in the image |
| `=` / `-` | Larger / smaller cells (1.5-4x the sphero's diameter) |
| `n` | New random maze, same size |
| `c` | Throw away the calibration and click the rectangle again |
| `h` | Show / hide the horizon (red) and the no-go band just below it (yellow) |
| `p` | Save a screenshot with the maze to `screenshots/` |
| `f` | Save the raw camera frame to `snapshot.png` |
| `q` | Quit |

Maze settings, in `MazeARConfig` (`src/reachy/maze_ar.py`):

| Setting | Meaning |
|---|---|
| `cell_in_spheros` | Cell width as a multiple of the sphero's diameter (default 2.5) |
| `sphero_mm` | BOLT diameter, 73 mm |
| `ref_w_mm`, `ref_d_mm` | Size of the floor rectangle you click. Default 600 x 400 mm. Must match what is on the floor |
| `anchor` | `False` = maze on the floor. `True` = flat maze attached to a printed ArUco marker 0 (`DICT_4X4_50`) |

Head settings (Reachy only), in `ReachyRobot` (`src/reachy/robot.py`):

| Setting | Meaning |
|---|---|
| `pitch` | Starting head tilt in degrees. Positive tilts the camera down |
| `head_x_mm` | Head offset forward/back in mm. Keep `-3` |
| `pitch_step`, `pitch_limit` | Degrees per `w` / `s` press (2) and the safe range (±35) |

### Sphero BOLT

Wake the sphero (tap it or take it off the charger), close the Sphero Edu / Play app on your phone,
put it on a smooth hard surface with clear space, make sure Bluetooth is on, then:

```bash
python main.py sphero
```

It connects (retrying up to 4 times), prints the battery if readable, then rolls for 1 second at
each speed. The LED color shows which speed is running:

| Speed | Color |
|---|---|
| 60 | magenta |
| 100 | blue |
| 140 | cyan |
| 180 | yellow |
| 220 | red |

White means paused. The first color at which it moves is the minimum usable speed on your surface.

## Floor calibration

The program needs to know how the floor maps into the image so the maze lies on it and stays below the
horizon. You give it that with the four clicks on the rectangle (near-left, near-right, far-right,
far-left); a wrong order is rejected with a message in the terminal.

**Use a big rectangle**, about 600 x 400 mm or more. A small one (such as a sheet of paper) makes the
horizon estimate unreliable, so the maze may be tiny or not appear. If that happens, press `c` and
click the corners again, more carefully.

**The wall.** If the camera sees a wall, the maze could still reach it, because the horizon is above
the point where the floor meets the wall. After calibrating, click where the floor ends (the base of
the wall) and the maze will stay in front of that point. This is optional. A click above the horizon
is rejected with a message in the terminal.

## Maze size and placement

The cell is `cell_in_spheros x 73` mm. The maze is the largest grid (3-30 cells each way) whose four
corners are in front of the camera, inside the frame, below the horizon by at least 5% of the frame
height, and whose far row of cells is still at least 16 px tall. The near edge sits near the bottom of
the frame and the maze is centered left-right. These limits are constants at the top of `FloorPlane`
in `src/reachy/floor.py`.

If not even a 3 x 3 maze fits, the window says so: press `-` for smaller cells, aim the camera lower
or farther from the wall, and calibrate again. Press `h` to see the horizon the program is using.

## Troubleshooting

**`No module named 'cv2'` (or another missing package).** The environment is not activated, or the
packages went into a different one. Activate `.venv` in the project folder and run the `pip install`
for your route again. For Route B, `No module named 'reachy_mini'` means you installed
`requirements.txt` instead of `requirements-reachy.txt`.

**Keys do nothing.** Click the video window first. Keys typed in the terminal are ignored.

**Head droops or sags when tilting (Reachy).** Keep `head_x_mm=-3`, lower `pitch` (try 22-24) and
restart the daemon. `/api/daemon/status` shows whether motors are still enabled and any control-loop
errors.

**Sphero does not move.** Use a hard smooth surface (not carpet), raise the speed (the BOLT often
needs more than 40-60), and charge it fully. The LEDs working only proves Bluetooth is connected, not
that the battery can drive the motors.

**Sphero will not connect.** Put the BOLT on its charger briefly to reset it, turn the computer's
Bluetooth off and on, wake the sphero, and make sure no phone app is connected to it.

**`couldn't read battery: IndexError`.** The BOLT returned an empty reply to the battery query.
Harmless; rolling is unaffected.

## macOS notes and fixes

**Permissions.** Allow your terminal app to use the camera (System Settings → Privacy & Security →
Camera) and Bluetooth (Privacy & Security → Bluetooth). Without Bluetooth, the sphero scan finds
nothing or fails. Without Camera, a phone or webcam will not open.

**`ImportError ... pyexpat ... Symbol not found: _XML_SetAllocTrackerActivationThreshold`.**
Seen with Homebrew Python 3.14.10 on macOS 26.2: the system `/usr/lib/libexpat.1.dylib` is older than
the one this Python build expects, so anything that imports `xml` breaks, including
`python3 -m venv` (an `ensurepip` error), `pip` and `reachy-mini-daemon`. Install a current expat and
point the dynamic linker at it for the affected commands:

```bash
brew install expat
export EXPAT_LIB="$(brew --prefix expat)/lib"      # /opt/homebrew/opt/expat/lib on Apple Silicon

# creating the environment (once)
DYLD_LIBRARY_PATH="$EXPAT_LIB" python3 -m venv .venv
DYLD_LIBRARY_PATH="$EXPAT_LIB" .venv/bin/pip install -r requirements.txt   # or requirements-reachy.txt

# starting the Reachy daemon (every time)
DYLD_LIBRARY_PATH="$EXPAT_LIB" .venv/bin/python -c "import sys; from reachy_mini.daemon.app.main import main; sys.exit(main())"
```

Once the environment exists, the variable is not needed to run the maze or sphero programs, only the
daemon. Use the `python -c` line above rather than setting the variable and running
`reachy-mini-daemon`: that command starts with `#!/bin/sh`, and macOS strips `DYLD_*` variables when
it launches a protected shell, so the setting never arrives.

**`BleakCharacteristicNotFoundError: Characteristic 00010002-... was not found`.** An intermittent
macOS Bluetooth failure right after connecting. The sphero program retries automatically. If it keeps
failing: put the BOLT on its charger briefly, toggle the Mac's Bluetooth off and on, and make sure no
phone app is connected.

**`uvc-util` will not build or find the camera.** It needs the Xcode command line tools
(`xcode-select --install`). `./uvc-util --list-devices` should list "Reachy Mini Camera" with the
Reachy plugged in.

**iPhone not found, or the wrong camera opens.** Continuity Camera needs iOS 16+, macOS 13+ and the
same Apple ID on both devices, and `--camera iphone` needs the USB cable. See Route A.

## Web UI (replaces the OpenCV window)

A browser page that walks you through setup, step by step, then shows the live video with the maze
drawn on the floor in perspective. It also has a Sphero panel (connect, battery, test roll), a log
that mirrors the terminal, a maze mini-map, and buttons plus the same keys as the OpenCV program.
Code in `webui/`.

```bash
source reachy-env/bin/activate
pip install -r requirements.txt -r webui/requirements.txt   # once

python -m webui --backend iphone --sphero SB-69F1   # iPhone on a USB cable
python -m webui --backend webcam --camera 0         # any webcam by index
python -m webui --backend reachy                    # Reachy Mini (./start_daemon.sh must be running)
python -m webui                                     # simulated camera, no hardware
# open http://localhost:8765   (options: --port, --k 1.5 for the study cell size)
```

The page prompts you through four steps:

1. **Aim**: point the camera at the floor so the Sphero and a rectangle of known size are in view.
2. **Rectangle**: enter the rectangle's size in mm, or pick a preset (600 x 400 poster, US Letter, A4).
3. **Corners**: click its corners on the video: near-left, near-right, far-right, far-left.
4. **Check**: put the Sphero in a cell; each should be about 2.5 Spheros wide. Then click **Looks right**.

After that, click the video where the floor ends to keep the maze off a wall. In the Sphero panel,
type its name (printed on it, e.g. `SB-69F1`; or pass `--sphero`), click **Connect**, then
**Test roll**. To drive it and run trials, see "Driving and the study" below.

Keys work anywhere on the page except in text boxes: `=`/`-` cell size, `n` new maze, `c` click
the corners again, `p` screenshot (`screenshots/maze_<date>_<time>.png`), `f` raw frame
(`snapshot.png`), and `w`/`s` tilt (Reachy only). Stop the server with Ctrl+C. Tests: see
`tests/README.md` (`pytest -q tests` and `node --test tests/js/*.test.mjs`).

## Driving and the study

The web UI drives the Sphero with a game controller (built for the PS5 controller), warns the
participant when a wall hit is predicted, and logs every trial. Code: `webui/drive.py`,
`webui/tracker.py`, `webui/cbf.py`, `webui/study.py`, `webui/static/gamepad.js`.

**Running a trial**

1. Finish the four setup steps so the maze lies on the floor.
2. Aim the Sphero: put it at the start with its **blue tail light facing the camera**, then click
   **Connect**. Pushing the stick up then drives it away from the camera, as on the screen.
3. Connect the controller (USB cable or Bluetooth) and press any button on it. The Study panel
   shows its name. Use Chrome or Safari 16.4+; Firefox cannot vibrate controllers.
4. Click the page once. Browsers block sound until you do.
5. Type the participant ID, pick the warning, click **Start trial**. A trial ends when the Sphero
   leaves through the exit (near-right), after 60 s, or with **End trial**.

**How it works**

- **Driving.** The page sends the left stick 10 times a second; the server turns it into a heading
  and speed and sends it to the Sphero unchanged (`set_heading` + `set_speed`). If the page goes
  quiet for 0.5 s (tab hidden, controller unplugged), the Sphero stops.
- **Tracking.** 15 times a second the server finds the Sphero in the video (Hough circles, sized
  from the floor calibration) and turns the bottom of the ball into floor mm. The page shows it as
  a ring: blue, or red while a wall hit is predicted.
- **Warning-only CBF.** For each wall, h = distance - (Sphero radius + half the drawn wall + 10 mm).
  A stick command that breaks dh/dt >= -alpha * h for some wall (alpha = 2/s) is a predicted wall
  hit: roughly, the Sphero would reach that wall within half a second. The command is never changed.
- **Warnings**, at most one per 0.75 s: haptic = controller vibration (250 ms), audio = 880 Hz beep
  from the laptop (150 ms), visual = one +/-20 degree antenna swing (Reachy backend only), baseline =
  none.
- **Log**: `logs/<participant>.csv`, one row per event: `trial_start`, `pos` (5 times a second),
  `predicted_hit`, `signal_result` (did the vibration or beep play), `bump`, `trial_end` (exit,
  timeout or ended).

Settings are in `webui/config.py`. Measure `MM_PER_S_PER_SPEED` on your floor first (full stick for
1 s, distance in mm / `DRIVE_MAX_SPEED`): it sets how early the warnings come.
