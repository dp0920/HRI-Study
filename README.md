# Maze Research: AR maze for a Sphero BOLT

A camera looks down at the floor and the web UI overlays a fixed maze on the live video, lying on
the floor in perspective. The camera is an iPhone (plugged in by USB cable) or a Reachy Mini's head
camera. Each maze cell is a fixed multiple of a Sphero BOLT's width, and the sphero is controlled
over Bluetooth LE.

## Hardware

- A camera: an iPhone on a USB cable (Route A), or a Reachy Mini Lite connected over USB (Route B).
  Another phone or a webcam also works (see Route A).
- A Sphero BOLT (this project's is `SB-C4A8`; pass `--name SB-XXXX` for another, e.g. `python src/sphero/main.py --name SB-69F1`)
- A computer with Bluetooth LE. Developed on macOS; the iPhone-by-cable camera and `uvc-util` are
  macOS-only (see "macOS notes and fixes").
- A smooth, hard, light-colored floor or table. **Carpet does not work**: the BOLT will not roll on it
  and the green lines are hard to see.

## Files

| File | What it does |
|---|---|
| `webui/` | The web UI and the study. Run it with `python -m webui` (see "Web UI") |
| `src/reachy/floor.py` | Floor geometry: calibration, horizon, placing the maze in perspective |
| `src/reachy/camera.py` | The `Camera` base class, the webcam and iPhone cameras, the Reachy exposure helper |
| `src/reachy/test.py` | Unit tests that need no hardware (simulated camera, camera classes): `python src/reachy/test.py` |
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
(`.venv/bin/python -m webui`; `.venv\Scripts\python -m webui` on Windows).

On macOS, if creating the environment or `pip install` fails with a `pyexpat` / `libexpat` error, or
with `ValueError: invalid literal for int() with base 10: ''` from `truststore`, see "macOS notes and
fixes". Install with `python -m pip`, not the `pip` command, when that fix applies.

### 2. Camera setup: choose one route

| Route | Camera | Install | Start with |
|---|---|---|---|
| **A. iPhone** | An iPhone on a USB cable, or another phone / webcam | `requirements.txt` | `python -m webui --backend iphone` |
| **B. Reachy** | The Reachy Mini's head camera | `requirements-reachy.txt` | `python -m webui --backend reachy` (daemon running) |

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

`--backend iphone` refuses to start unless the iPhone is connected by cable (a wireless-only phone or
the laptop's webcam is rejected), and is macOS only. Without that check, use
`--backend webcam --camera <index>` for any webcam.

**A4. Mount the phone.** Landscape on a tripod or stand, looking down at the floor: lens about 60 cm
above the floor, tilted down about 25-30°, with the whole play area in view. There is no head to tilt,
so aim the camera by moving the phone. If you move it after calibrating, calibrate again.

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

**B5. Start the daemon.** In its own terminal tab, from the project folder, and leave it running:

```bash
./start_daemon.sh
```

Check it: `curl http://localhost:8000/api/daemon/status` should show `"state":"running"`.

On macOS, always start the daemon with this script, never by running `reachy-mini-daemon` yourself.
The script works around a Homebrew Python / libexpat mismatch that otherwise crashes the daemon with
a `pyexpat` error (see "macOS notes and fixes"). It does not need the environment activated.

**B6. Start the web UI** (see "Web UI") and tilt the head from the page. The starting tilt is `PITCH`
and the head offset `HEAD_X_MM` (keep `-3`), both in `webui/config.py`.

Next: "3. The play area".

### 3. The play area

1. Put the play surface in front of the camera, evenly lit, with no glare.
2. Put the Sphero BOLT on it, inside the camera's view, with a few sphero diameters of free space around it.
3. Lay the ArUco marker flat on the floor (see "Web UI").
4. Do not move the camera, the surface or the marker after calibrating.

### Sphero BOLT

Wake the sphero (tap it or take it off the charger), close the Sphero Edu / Play app on your phone,
put it on a smooth hard surface with clear space, make sure Bluetooth is on, then:

```bash
python src/sphero/main.py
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

The floor is fitted as a camera with no roll (focal length, tilt, height and where the reference
lies), so lines across the view come out exactly level however the reference sits. If the corners do
not fit such a camera (a phone held rolled by more than about 5 degrees), it falls back to the plain
homography through the four points.

## Troubleshooting

**`No module named 'cv2'` (or another missing package).** The environment is not activated, or the
packages went into a different one. Activate `.venv` in the project folder and run the `pip install`
for your route again. For Route B, `No module named 'reachy_mini'` means you installed
`requirements.txt` instead of `requirements-reachy.txt`.

**Head droops or sags when tilting (Reachy).** Keep `HEAD_X_MM = -3`, lower `PITCH` (try 22-24) and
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

**`ImportError ... pyexpat ... Symbol not found: _XML_SetAllocTrackerActivationThreshold`**, or
**`ValueError: invalid literal for int() with base 10: ''`** from pip's `truststore`.
Seen with Homebrew Python 3.14.10 on macOS 26.2: the system `/usr/lib/libexpat.1.dylib` is older than
the one this Python build expects, so anything that imports `xml` breaks, including
`python3 -m venv` (an `ensurepip` error), `pip` (the `truststore` error, because `plistlib` cannot
load and `platform.mac_ver()` comes back empty) and `reachy-mini-daemon`. Install a current expat and
point the dynamic linker at it for the affected commands:

```bash
brew install expat
export EXPAT_LIB="$(brew --prefix expat)/lib"      # /opt/homebrew/opt/expat/lib on Apple Silicon

# creating the environment (once)
DYLD_LIBRARY_PATH="$EXPAT_LIB" python3 -m venv .venv

# installing or updating packages (any time requirements change)
DYLD_LIBRARY_PATH="$EXPAT_LIB" .venv/bin/python -m pip install -r requirements.txt   # or requirements-reachy.txt, webui/requirements.txt

# starting the Reachy daemon (every time)
./start_daemon.sh
```

Once the environment exists, the variable is not needed to run the sphero or web UI programs.
It is needed for `pip install` and for the daemon.

Always call Python directly (`.venv/bin/python -m pip ...`, as above) rather than the `pip` or
`reachy-mini-daemon` commands: those scripts start with `#!/bin/sh`, and macOS strips `DYLD_*`
variables when it launches a protected shell, so the setting never arrives. `./start_daemon.sh` does
this for you (it sets the variable and calls Python directly), so use it and never run
`reachy-mini-daemon` yourself. A permanent fix needs a Homebrew or macOS update that puts the two
expat versions back in line.

**`BleakCharacteristicNotFoundError: Characteristic 00010002-... was not found`.** An intermittent
macOS Bluetooth failure right after connecting. The sphero program retries automatically. If it keeps
failing: put the BOLT on its charger briefly, toggle the Mac's Bluetooth off and on, and make sure no
phone app is connected.

**`uvc-util` will not build or find the camera.** It needs the Xcode command line tools
(`xcode-select --install`). `./uvc-util --list-devices` should list "Reachy Mini Camera" with the
Reachy plugged in.

**iPhone not found, or the wrong camera opens.** Continuity Camera needs iOS 16+, macOS 13+ and the
same Apple ID on both devices, and `--backend iphone` needs the USB cable. See Route A.

## Web UI

A browser page that walks you through setup, step by step, then shows the live video with the maze
drawn on the floor in perspective. It also has a Sphero panel (connect, battery, test roll), a log
that mirrors the terminal, a maze mini-map, and buttons plus keyboard shortcuts.
Code in `webui/`.

```bash
source reachy-env/bin/activate
pip install -r requirements.txt -r webui/requirements.txt   # once (macOS pyexpat error: see "macOS notes and fixes")

python -m webui --backend iphone --sphero SB-69F1   # iPhone on a USB cable
python -m webui --backend webcam --camera 0         # any webcam by index
python -m webui --backend reachy                    # Reachy Mini (./start_daemon.sh must be running)
python -m webui                                     # simulated camera, no hardware
# open http://localhost:8765   (options: --port, --maze N for the first maze)
```

The page prompts you through three steps. The reference is always an ArUco marker whose black square is
123 mm (`MARKER_MM` in `webui/config.py`); there is nothing to enter.

1. **Aim**: point the camera at the floor so the Sphero and the ArUco marker are in view.
2. **Corners**: click **Detect marker**: the camera finds the corners itself. (Or click the corners by
   hand: near-left, near-right, far-right, far-left.)
3. **Check**: the study's maze is drawn on the floor just beyond the marker. Check that it lies flat and
   that its cells look about 3.5 Spheros wide (`STUDY_CELL_IN_SPHEROS`), then click **Looks right**. Before each trial, put the
   Sphero on the entrance (the gap in the far wall, far-left).

**The study's mazes are fixed.** Every participant gets exactly the same walls, the same size and the same
place relative to the marker: the maze is centred on the marker, its near edge 80 mm (`MAZE_GAP_MM`) past
the marker's far edge, so nothing about it depends on where the Sphero was or how the camera was aimed.
The only thing the marker supplies is the scale in mm. There are 3 mazes in `webui/maze_bank_data.py`,
one per warning condition (6 x 6 cells; entrance far-left, exit near-right; cells `STUDY_CELL_IN_SPHEROS` = 3.5 Spheros = 255.5 mm,
so about 83 mm free either side of the 73 mm Sphero; the maze is 1.5 m square. They were generated at 2.5, and
only the scale changed). They were generated, not drawn by hand, to be the
same difficulty (every metric below is equal across all 3) yet different layouts (no two share more than
75% of their passages, over every rotation and flip that keeps entrance and exit):

| metric | value | meaning |
|---|---|---|
| path | 23 | cells on the way from entrance to exit |
| turns | 14 | corners on that way |
| dead ends | 4 | cells with one opening, off the way |
| decisions | 3 | cells on the way with 3 or more openings |
| straight | 4 | longest straight run, in cells |

**Which maze, which warning.** Leave the Warning box on *Planned*. Every participant starts with
**baseline** (no warning), so you capture how they do unaided; the other two warnings follow in a random
order, and the three mazes are shuffled into an independent random order (so which maze goes with which
warning is random). The shuffles are seeded from the participant ID and `STUDY_SEED`, so the same ID always
gets the same plan. **Start trial** runs the participant's next unfinished trial, switches the maze on the
floor to its own, and refuses once all three are done. The count comes from the participant's CSV, so a
restart carries on. A trial that is ended early still counts. Picking a warning by hand skips the plan (for
practice), using whichever maze the Maze box or `n` shows. The maze number is a column of the trial CSV
(`maze`). Do not change the bank once trials have started.
If the maze does not fit in view beyond the marker, the page says so: move the marker nearer the camera
or aim the camera so more floor is in view.

**ArUco marker as the reference.** A printed or displayed ArUco marker (4x4 dictionary, id 0) is found to a
fraction of a pixel. Its black square must really be 123 mm: **measure it with a ruler**, and if it differs
change `MARKER_MM`. To make one:

```bash
python -c "import cv2; a = cv2.aruco; "\
"cv2.imwrite('marker.png', a.generateImageMarker(a.getPredefinedDictionary(a.DICT_4X4_50), 0, 800))"
```

Print it with white paper around it, scaled so the black square is 123 mm. The marker can lie at any angle to the camera, because the maze is levelled to the picture. Keep
glare off it. A bigger marker is more accurate: with a small one, a fraction of a pixel of error in the
corners moves the far end of the maze by a few centimetres, because the maze is measured from the marker.

Optionally, once the setup is done, click the video where the floor ends (a wall); if the maze would
run past it, no maze fits. In the Sphero panel, type its name (printed on it, e.g. `SB-69F1`; or pass `--sphero`), click **Connect**, then
**Test roll**. To drive it and run trials, see "Driving and the study" below.

Keys work anywhere on the page except in text boxes: `n` next maze, `c` detect the marker
again, `p` screenshot (`screenshots/maze_<date>_<time>.png`), `f` raw frame
(`snapshot.png`), and `w`/`s` tilt (Reachy only). Stop the server with Ctrl+C. Tests: see
`tests/README.md` (`pytest -q tests` and `node --test tests/js/*.test.mjs`).

## Driving and the study

The web UI drives the Sphero with a game controller (built for the PS5 controller), warns the
participant when a wall hit is predicted, and logs every trial. Code: `webui/drive.py`,
`webui/tracker.py`, `webui/walls.py`, `webui/study.py`, `webui/static/gamepad.js`.

**Running a trial**

1. Finish the three setup steps so the maze lies on the floor.
2. Aim the Sphero: put it on the entrance and click **Connect**. Then, once the page shows the ring on it
   (the camera sees its light), click **Aim Sphero**. It rolls forward for about 0.7 s, the camera sees
   which way it really went, and from then on every heading is turned by the difference. Pushing the
   stick up then drives it away from the camera, and down toward it, however the Sphero was facing when
   it connected. Rolling moved it, so put it back on the entrance. Aim again if the direction ever drifts
   (a hard knock, or a long session). Aiming is not possible during a trial, and a new connection forgets it.
3. Connect the controller (USB cable or Bluetooth) and press any button on it. The Study panel
   shows its name. Use Chrome or Safari 16.4+; Firefox cannot vibrate controllers.
4. Type the participant ID, leave the warning on *Planned*, click **Start trial**. A trial ends when the Sphero
   leaves through the exit (near-right), after 60 s, or with **End trial**. A large clock counts down on the video
   (red for the last 10 s). A warning from the server (for example a missing participant ID) is shown in a
   red bar at the top of the page for a few seconds.

**How it works**

- **Driving.** The page sends the left stick 10 times a second; the server turns it into a heading
  and speed and sends them to the Sphero (`set_heading` + `set_speed`), except that the speed is cut while a
  wall hit is predicted (see **Slowing**, below). If the page goes
  quiet for 0.5 s (tab hidden, controller unplugged), the Sphero stops.
- **Tracking.** When the Sphero connects, its whole 8x8 LED matrix is set to bright magenta (`TRACK_LED_RGB` in
  `webui/config.py`). 15 times a second the server looks for a magenta blob in the video, takes the
  bottom of the ball (where it touches the floor, sized from the floor calibration) and turns it into
  floor mm. The page shows it as a ring: blue, or red while a wall hit is predicted. During a trial the ring stays blue, because a red ring would be a visual warning in every condition. A chrome ball on
  grey carpet gave a circle detector nothing to find, so the light is what the tracker sees: do not
  cover the Sphero, and keep other magenta things out of the picture. If the ring is missing, check
  that the Sphero is connected (its light is magenta), and change `TRACK_LED_RGB` to a colour nothing
  else in the room has.
- **Walls** (`webui/walls.py`), in every condition (baseline too). One rule: the Sphero may move toward
  a wall only as fast as it can still stop before it, speed toward the wall <= room / `WALL_REACTION_S`
  (0.7 s). Room is measured from where it **will be** in 0.7 s (its position plus its measured velocity
  times 0.7 s) to a line `WALL_MARGIN_MM` (25 mm) short of touching the wall. Speed along the wall is
  never limited. So straight at a wall it slows to a stop, at an angle it slides along the wall, round a
  wall's end it curves, and into a corner it stops. Each wall remembers which side the Sphero belongs on,
  so if it overshoots a wall's line it can still only slide or back out, never go on through. The 0.7 s
  covers the camera and Bluetooth delay and the braking: measured, it went 150-215 mm after a stop from
  full speed. Applied when the stick arrives and again on every camera fix; with no tracking, nothing is
  changed. The stick's own command is what is logged in `heading`/`speed`. A slide (along a wall, round
  its end) is sent at no less than `SLIDE_MIN_SPEED` (25), since the Sphero barely moves below that; if the
  safe slide would be slower, it slides purely sideways round the obstacle instead of crawling.
- **Aim tracking** (`AIM_TRACK`): the Sphero's own heading drifts, and an aim that is off makes the stick
  and the wall rules push it the wrong way (it gets stuck at walls, or crosses them). While it drives
  on one heading, the camera's view of where it actually rolls is compared with that heading, and half
  the difference is corrected (`AIM_TRACK_GAIN`). Corrections over 25 degrees are shown in the log.
  "Aim Sphero" at setup is still needed for a good start.
- **Warnings**, at most one per 0.75 s: haptic = controller vibration (250 ms), visual = one +/-20 degree
  antenna swing (Reachy backend only), baseline = none.
- **Log**: `logs/<participant>.csv`, one row per event: `trial_start`, `stick` (the controller's left
  stick, `stick_x`/`stick_y`, about 10 a second; the note says `wall: sent heading H, speed N` when the wall rule changed the command),
  `pos` (5 times a second), `predicted_hit` (the wall rule had to change the command: the warning goes out),
  `signal_result` (did the vibration play), `bump` (the tracked Sphero touched a wall), `trial_end`
  (exit, timeout or ended; the exit counts only once the Sphero has been inside the maze during that
  trial). **Trials alternate direction:** each starts at whichever gap the Sphero is nearer (far-left or
  near-right) and finishes at the other, so after one ends at the exit the next starts right there, with
  no carrying back. The route is in the `trial_start` note (`far-left to near-right` or the reverse). Every row also has the
  participant, trial, condition and maze.

Settings are in `webui/config.py`. Measure `MM_PER_S_PER_SPEED` on your floor first (full stick for
1 s, distance in mm / `DRIVE_MAX_SPEED`): it sets how early the warnings come.
