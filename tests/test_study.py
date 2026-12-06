import csv

import pytest

from webui import config
from webui.log import LogBus
from webui.state import AppState
from webui.study import Study


class FakeSphero:
    bolt = None
    aim_offset = 0

    def __init__(self):
        self.calls = []

    def drive(self, heading, speed):
        self.calls.append((heading, speed))


class FakeTracker:
    def __init__(self):
        self.fix = None

    def locate(self):
        return self.fix

    def forget(self):
        pass


@pytest.fixture
def study(tmp_path):
    s = Study(AppState((1920, 1080), None, LogBus()), FakeSphero(), FakeTracker(), LogBus(),
              out_dir=tmp_path, clock=lambda: s.now)
    s.now = 0.0
    s.sent = []
    s.send = s.sent.append
    return s


def at(study, x, y):
    """The camera sees the Sphero at (x, y); run one loop tick."""
    study.tracker.fix = {"px": [x, y, 10]}
    study.tick()


def cell_center(study, col, row):
    box = study.state.box
    return box.x0 + (col + 0.5) * box.cell, box.y0 + (row + 0.5) * box.cell


def rows(study):
    with open(study.trial_log.path, newline="") as f:
        return list(csv.DictReader(f))


def test_the_sphero_stops_before_a_wall(study):
    box = study.state.box
    at(study, box.x0 + 1.5 * box.cell, box.y0 + 50)              # second column, 50 px under the top wall
    study.drive(0, -1)                          # push up, into the wall
    assert study.sphero.calls[-1] == (None, 0)
    study.drive(0, 1)                           # back away
    assert study.sphero.calls[-1][1] > 0


def test_the_sphero_stops_if_the_camera_loses_it_during_a_trial(study):
    study.start_trial("P1", "haptic")
    study.drive(0, -1)
    assert study.sphero.calls[-1] == (None, 0)


def test_the_aim_is_corrected_while_driving(study):
    for t, (x, y) in [(0, (200, 500)), (0.7, (200, 500)), (1.1, (220, 465))]:   # outside the maze, no walls
        study.now = t
        study.drive(0, -1)                      # the stick says up the screen...
        at(study, x, y)                         # ...but it goes 30° right
    assert study.sphero.aim_offset == 345      # turned back by half the error


def test_a_trial_needs_a_participant(study):
    study.start_trial("", "haptic")
    assert not study.running
    study.start_trial("P1", "haptic")
    assert study.running and rows(study)[0]["event"] == "trial_start"


def test_the_stick_drives_the_sphero(study):
    study.drive(0, -1)
    assert study.sphero.calls[-1] == (0, config.DRIVE_MAX_SPEED)


def near_top_wall(study):
    """Put the Sphero in the second column, just under the top wall."""
    box = study.state.box
    at(study, box.x0 + 1.5 * box.cell, box.y0 + 50)


def test_being_stopped_by_a_wall_counts_one_bump_and_warns(study):
    study.start_trial("P1", "haptic")
    near_top_wall(study)
    study.drive(0, -1)                          # push into the wall
    study.tick()
    study.tick()                                # still pushing: the same bump
    assert study.bumps == 1
    assert [m for m in study.sent if m["type"] == "signal"][0]["kind"] == "haptic"
    study.drive(0, 0)                           # let go, then push again
    study.tick()
    study.drive(0, -1)
    study.tick()
    assert study.bumps == 2


def test_sliding_along_a_wall_does_not_warn(study):
    study.start_trial("P1", "haptic")
    near_top_wall(study)
    study.drive(1, -0.2)                        # mostly along the wall, a little into it
    study.tick()
    assert study.bumps == 0


def test_baseline_counts_bumps_without_a_warning(study):
    study.start_trial("P1", "baseline")
    near_top_wall(study)
    study.drive(0, -1)
    study.tick()
    assert study.bumps == 1 and not [m for m in study.sent if m["type"] == "signal"]


def test_driving_out_of_the_exit_ends_the_trial(study):
    study.start_trial("P1", "haptic")
    maze, box = study.state.maze, study.state.box
    at(study, *cell_center(study, maze.exit_col, maze.rows - 1))
    x, _ = cell_center(study, maze.exit_col, 0)
    at(study, x, box.y0 + maze.rows * box.cell + box.cell / 2)
    assert not study.running and study.trials[-1]["reason"] == "exit"
    assert study.sphero.calls[-1] == (None, 0)


def test_time_running_out_ends_the_trial(study):
    study.start_trial("P1", "haptic")
    study.now = config.TRIAL_SECONDS
    study.tick()
    assert not study.running and study.trials[-1]["reason"] == "timeout"
    assert rows(study)[-1]["event"] == "trial_end"
