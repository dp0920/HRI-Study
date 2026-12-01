import csv
import time

import pytest

from webui import config
from webui.maze import Maze
from webui.study import Study

from test_state import calibrate, make


def open_maze(cols, rows):
    """Only the border walls, with the entrance (far-left) and exit (near-right) gaps."""
    h = [[r in (0, rows)] * cols for r in range(rows + 1)]
    h[0][0] = h[rows][cols - 1] = False
    v = [[c in (0, cols) for c in range(cols + 1)] for _ in range(rows)]
    return Maze(cols, rows, h, v)


class FakeTracker:
    def __init__(self):
        self.mm = None

    def locate(self, floor, layout):
        return None if self.mm is None else {"px": [0, 0, 10], "mm": list(self.mm)}

    def forget(self):
        pass


class FakeSphero:
    def __init__(self):
        self.bolt, self.drives = object(), []

    def drive(self, heading, speed):
        self.drives.append((heading, speed))


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def rig(tmp_path):
    state = make()
    calibrate(state)
    lay = state.layout
    state.maze = open_maze(lay.cols, lay.rows)
    clock, sent, changes = Clock(), [], []
    study = Study(state, FakeSphero(), FakeTracker(), state.head, state.log, out_dir=tmp_path, clock=clock)
    study.send, study.on_change = sent.append, lambda: changes.append(1)
    x0, y0, cell = lay.origin[0], lay.origin[1], lay.cell_mm
    spots = {
        "near_wall": (x0 + cell / 2, y0 + 80),          # 80 mm from the near border, first column
        "on_wall": (x0 + cell / 2, y0 + 30),            # overlapping the near border
        "middle": (x0 + lay.cols * cell / 2, y0 + lay.rows * cell / 2),
        "out_exit": (x0 + (lay.cols - 0.5) * cell, y0 - 60),
    }
    return study, sent, changes, clock, spots, tmp_path


def rows(tmp_path, participant="P01"):
    with open(tmp_path / config.LOG_DIR / f"{participant}.csv", newline="") as f:
        return list(csv.DictReader(f))


def events(tmp_path):
    return [r["event"] for r in rows(tmp_path) if r["event"] != "pos"]


def signals(sent):
    return [m for m in sent if m["type"] == "signal"]


def toward_near_wall(study, clock, spots):
    study.tracker.mm = spots["near_wall"]
    study.drive(0, 1)                                    # stick down: toward the camera
    study.tick()


def test_a_trial_needs_a_participant_and_a_maze(rig):
    study, *_ = rig
    study.start_trial("", "haptic")
    study.start_trial("P01", "smell")
    assert not study.running
    study.state.maze = None
    study.start_trial("P01", "haptic")
    assert not study.running
    assert "no maze yet" in study.log.history[-1]["text"]


def test_haptic_trial_end_to_end(rig):
    study, sent, changes, clock, spots, tmp = rig
    study.start_trial("P 01!", "haptic")                # cleaned to P01
    assert study.running and study.participant == "P01" and study.trial == 1

    toward_near_wall(study, clock, spots)
    assert signals(sent) == [{"type": "signal", "id": 1, "kind": "haptic",
                              "ms": config.RUMBLE_MS, "strength": config.RUMBLE_STRENGTH}]
    assert study.sphero.drives[-1] == (180, config.DRIVE_MAX_SPEED)   # the command went through unchanged

    clock.now += 0.1
    study.drive(0, 1)
    study.tick()                                         # still heading at the wall: one warning only
    assert len(signals(sent)) == 1

    study.handle("signal_result", {"id": 1, "kind": "haptic", "ok": True, "note": "complete"})
    clock.now += 0.1
    study.tracker.mm = spots["on_wall"]
    study.drive(0, 1)
    study.tick()                                         # the Sphero overlaps the drawn wall
    assert study.bumps == 1

    clock.now = study.t0 + config.TRIAL_SECONDS
    study.tick()
    assert not study.running and changes
    assert study.sphero.drives[-1] == (None, 0)          # stopped at the end of the trial
    assert events(tmp) == ["trial_start", "predicted_hit", "signal_result", "bump", "trial_end"]
    end = rows(tmp)[-1]
    assert end["note"] == "timeout; 1 warnings, 1 bumps" and end["condition"] == "haptic"
    hit = [r for r in rows(tmp) if r["event"] == "predicted_hit"][0]
    assert hit["heading"] == "180" and float(hit["h_mm"]) < 80


@pytest.mark.parametrize("condition", ["audio", "visual", "baseline"])
def test_each_condition_gives_its_own_warning(rig, condition):
    study, sent, _, clock, spots, tmp = rig
    study.start_trial("P01", condition)
    toward_near_wall(study, clock, spots)
    if condition == "audio":
        assert signals(sent)[0]["kind"] == "audio" and signals(sent)[0]["hz"] == config.BEEP_HZ
    elif condition == "visual":
        for _ in range(100):                             # the antennas move on their own thread
            if "wiggle" in study.head.calls:
                break
            time.sleep(0.01)
        assert "wiggle" in study.head.calls and not signals(sent)
    else:
        assert not signals(sent) and "wiggle" not in study.head.calls
    hit = [r for r in rows(tmp) if r["event"] == "predicted_hit"][0]
    assert hit["condition"] == condition


def test_no_warning_when_driving_safely_or_standing_still(rig):
    study, sent, _, clock, spots, tmp = rig
    study.start_trial("P01", "haptic")
    study.tracker.mm = spots["middle"]
    study.drive(1, 0)                                    # along the middle of the open maze
    study.tick()
    study.tracker.mm = spots["near_wall"]
    study.drive(0, 0)                                    # close to a wall but stopped
    study.tick()
    assert not signals(sent) and study.warnings == 0


def test_warnings_are_spaced_out(rig):
    study, sent, _, clock, spots, _ = rig
    study.start_trial("P01", "haptic")
    toward_near_wall(study, clock, spots)
    for dt, stick in ((0.1, (0, 0)), (0.1, (0, 1)), (config.WARN_REFRACTORY_S, (0, 0)), (0.1, (0, 1))):
        clock.now += dt
        study.drive(*stick)
        study.tick()
    assert [m["id"] for m in signals(sent)] == [1, 2]   # the quick second approach was too soon


def test_jitter_at_a_wall_is_one_bump(rig):
    study, _, _, clock, spots, _ = rig
    study.start_trial("P01", "baseline")
    x, y = spots["on_wall"]
    r_contact = study._current_barrier().r_contact
    for dy in (0, r_contact + 2 - 30, 0, r_contact + 2 - 30):   # in, 2 mm clear, in, 2 mm clear
        clock.now += 0.1
        study.tracker.mm = (x, y + dy)
        study.tick()
    assert study.bumps == 1
    study.tracker.mm = spots["middle"]                          # well clear: the bump is over
    study.tick()
    study.tracker.mm = spots["on_wall"]
    study.tick()
    assert study.bumps == 2


def test_leaving_through_the_exit_ends_the_trial(rig):
    study, _, changes, _, spots, tmp = rig
    study.start_trial("P01", "baseline")
    study.tracker.mm = spots["out_exit"]
    study.tick()
    assert not study.running and changes
    assert rows(tmp)[-1]["note"].startswith("exit")


def test_the_sphero_stops_when_the_stick_goes_quiet(rig):
    study, _, _, clock, _, _ = rig
    study.drive(0, -1)
    clock.now += config.DRIVE_TIMEOUT_S + 0.1
    study.tick()
    assert study.sphero.drives[-1] == (None, 0) and study.speed == 0


def test_trial_numbers_continue_after_a_restart(rig):
    study, _, _, _, _, tmp = rig
    study.start_trial("P01", "haptic")
    study.end_trial("ended")
    again = Study(study.state, FakeSphero(), FakeTracker(), None, study.log, out_dir=tmp)
    again.start_trial("P01", "audio")
    assert again.trial == 2
    assert [r["trial"] for r in rows(tmp) if r["event"] == "trial_start"] == ["1", "2"]


def test_the_page_gets_the_trial_and_the_tracked_sphero(rig):
    study, sent, _, _, spots, _ = rig
    study.start_trial("P01", "audio")
    study.tracker.mm = spots["middle"]
    study.tick()
    track = [m for m in sent if m["type"] == "track"][-1]
    assert track["sphero"]["mm"] == list(spots["middle"]) and track["h"] > 0
    assert track["study"]["running"] and track["study"]["seconds_left"] == config.TRIAL_SECONDS
    assert study.to_dict()["conditions"] == list(config.CONDITIONS)
