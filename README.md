# Sphero AR Maze

A Reachy Mini's camera watches a Sphero BOLT on the floor, and a web page draws a flat maze over the live
video. Participants drive the Sphero through the maze with a game controller. The system stops the Sphero
at the virtual walls and, when the participant pushes against one, warns them with a controller vibration
(haptic), beeps from the Reachy's speaker (audio), or nothing (baseline). The study compares the three.

The paper is `paper.tex`; its figures are in `figures/`.

## Setup

You need a Reachy Mini (on USB), a Sphero BOLT, a game controller, and Chrome or Safari.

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

Open http://localhost:8765 and follow the **Study guide** panel. It walks you through connecting the
Sphero and running each participant's session.

To try the page without any hardware, run `python -m webui`.

Results are saved in `logs/` (trial data) and `results/` (questionnaires). Settings are in
`webui/config.py`.

## Analysis

`analysis/plots.py` reproduces the paper's results: it reads the trial logs (`logs/P2026*.csv`) and the
questionnaires (`results/part_a.csv`, `part_b.csv`, `part_c.csv`), prints every statistic reported in the
paper, and writes the results figures to `figures/results_*.pdf`.

```bash
source .venv/bin/activate
python -m pip install matplotlib==3.11.2 scipy==1.18.1
python analysis/plots.py
```

## Tests

```bash
python -m pytest -q tests
node --test tests/js/*.test.mjs
```

## Troubleshooting

- **Sphero won't connect:** put it on its charger briefly, toggle Bluetooth, and close the Sphero app on
  your phone.
- **Camera can't see the Sphero:** make sure it's connected (glowing red) and in view.
- **No beep:** the Reachy plays it. If the laptop is playing it instead (no Reachy speaker), click the page
  once; browsers block sound until you do.
- **`pyexpat` error on macOS:** run `brew install expat`, then prefix the `venv` and `pip` commands with
  `DYLD_LIBRARY_PATH="$(brew --prefix expat)/lib"`. Always start the daemon with `./start_daemon.sh`.
