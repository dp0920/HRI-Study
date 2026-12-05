# Sphero AR Maze

A Reachy Mini's camera watches a Sphero BOLT on the floor, and a web page draws a maze onto the live
video. Participants drive the Sphero through the maze with a game controller and get a vibration, a
beep, or no warning when they are about to hit a wall.

## Setup

You need a Reachy Mini (on USB), a Sphero BOLT, a game controller, a printed ArUco marker (4×4, id 0,
black square 123 mm), and Chrome or Safari.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-reachy.txt -r webui/requirements.txt
```

Allow your terminal to use the camera and Bluetooth when asked.

## Run

In one terminal, start the Reachy daemon and leave it running:

```bash
./start_daemon.sh
```

In another, start the web UI with your Sphero's name (printed on it):

```bash
source .venv/bin/activate
python -m webui --backend reachy --sphero SB-69F1
```

Open http://localhost:8765 and follow the **Study guide** panel. It walks you through setting up the
camera and marker, connecting the Sphero, and running each participant's session.

To try the page without any hardware, run `python -m webui`.

Results are saved in `logs/` (trial data) and `results/` (questionnaires). Settings are in
`webui/config.py`.

## Tests

```bash
python -m pytest -q tests
node --test tests/js/*.test.mjs
```

## Troubleshooting

- **Sphero won't connect:** put it on its charger briefly, toggle Bluetooth, and close the Sphero app on
  your phone.
- **Camera can't see the Sphero:** make sure it's connected (glowing magenta) and in view.
- **No beep:** the Reachy plays it. If the laptop is playing it instead (no Reachy speaker), click the page
  once; browsers block sound until you do.
- **`pyexpat` error on macOS:** run `brew install expat`, then prefix the `venv` and `pip` commands with
  `DYLD_LIBRARY_PATH="$(brew --prefix expat)/lib"`. Always start the daemon with `./start_daemon.sh`.
