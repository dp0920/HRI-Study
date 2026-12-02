import csv
import time

import pytest

from webui import config
from webui.maze import Maze
from webui.study import Study, plan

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
    return [r["event"] for r in rows(tmp_path) if r["event"] not in ("pos", "stick")]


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


@pytest.mark.parametrize("condition", ["visual", "baseline"])
def test_each_condition_gives_its_own_warning(rig, condition):
    study, sent, _, clock, spots, tmp = rig
    study.start_trial("P01", condition)
    toward_near_wall(study, clock, spots)
    if condition == "visual":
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


def test_the_exit_can_be_in_any_column(rig):
    study, _, changes, _, spots, tmp = rig
    lay, maze = study.state.layout, study.state.maze
    maze.h[lay.rows][lay.cols - 1], maze.h[lay.rows][1], maze.exit_col = True, False, 1
    x0, y0 = lay.origin
    study.start_trial("P01", "baseline")
    study.tracker.mm = spots["out_exit"]                    # past the near edge, in the LAST column: a wall
    study.tick()
    assert study.running
    study.tracker.mm = (x0 + 1.5 * lay.cell_mm, y0 - 60)    # past the near edge, in the exit's column
    study.tick()
    assert not study.running and rows(tmp)[-1]["note"].startswith("exit")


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
    again.start_trial("P01", "baseline")
    assert again.trial == 2
    assert [r["trial"] for r in rows(tmp) if r["event"] == "trial_start"] == ["1", "2"]


def test_the_page_gets_the_trial_and_the_tracked_sphero(rig):
    study, sent, _, _, spots, _ = rig
    study.start_trial("P01", "baseline")
    study.tracker.mm = spots["middle"]
    study.tick()
    track = [m for m in sent if m["type"] == "track"][-1]
    assert track["sphero"]["mm"] == list(spots["middle"]) and track["h"] > 0
    assert track["study"]["running"] and track["study"]["seconds_left"] == config.TRIAL_SECONDS
    assert study.to_dict()["conditions"] == list(config.CONDITIONS)


def test_every_row_says_which_maze_it_is(rig):
    study, _, _, _, _, tmp = rig
    study.state.maze_id = study.state.maze.maze_id = 3
    study.start_trial("P01", "haptic")
    study.end_trial("ended")
    got = rows(tmp)
    assert got and {r["maze"] for r in got} == {"3"}
    assert "maze 3:" in got[0]["note"]


# ---- the plan: the conditions in a random order, each with its own maze ----

IDS = [1, 2, 3]


def test_a_plan_uses_every_condition_and_every_maze_once():
    turns = plan("P01", IDS)
    assert sorted(c for c, _ in turns) == sorted(config.CONDITIONS)
    assert sorted(m for _, m in turns) == IDS


def test_the_same_participant_always_gets_the_same_plan_and_others_differ():
    assert plan("P01", IDS) == plan("P01", IDS)
    assert len({tuple(plan(f"P{i:02d}", IDS)) for i in range(1, 31)}) > 5       # orders and pairings vary
    plans = [plan(f"P{i:02d}", IDS) for i in range(1, 61)]
    assert all(p[0][0] == config.FIRST_CONDITION == "baseline" for p in plans)  # unaided first, always
    assert len({p[1][0] for p in plans}) == 2                                    # the other two swap places
    assert {p[0][1] for p in plans} == set(IDS)                                  # any maze can be the first


def test_planned_trials_run_the_plan_in_order_then_stop(rig):
    study, _, _, _, _, tmp = rig
    turns = plan("P01", IDS)
    for i, (condition, maze_id) in enumerate(turns):
        study.start_trial("P01", config.AUTO)
        assert study.running and (study.condition, study.maze_id) == (condition, maze_id)
        assert study.state.maze.maze_id == maze_id == study.state.maze_id        # the maze on the floor changed
        study.end_trial("ended")
    study.start_trial("P01", config.AUTO)
    assert not study.running and "all 3 trials" in study.log.history[-1]["text"]
    starts = [r for r in rows(tmp) if r["event"] == "trial_start"]
    assert [(r["condition"], r["maze"]) for r in starts] == [(c, str(m)) for c, m in turns]


def test_a_restart_carries_on_with_the_plan(rig):
    study, _, _, _, _, tmp = rig
    study.start_trial("P01", config.AUTO)
    study.end_trial("ended")
    again = Study(study.state, FakeSphero(), FakeTracker(), None, study.log, out_dir=tmp)
    again.start_trial("P01", config.AUTO)
    assert (again.condition, again.maze_id) == plan("P01", IDS)[1]


def test_picking_a_condition_by_hand_skips_the_plan(rig):
    study, *_ = rig
    study.state.select_maze(2)
    study.start_trial("P01", "baseline")
    assert study.running and study.condition == "baseline" and study.maze_id == 2


def test_every_stick_position_of_a_trial_is_logged_and_none_outside_one(rig):
    study, *_, tmp = rig
    study.start_trial("P01", "haptic")
    study.drive(0, 0)
    study.drive(0.5, -1.0)
    study.end_trial("ended")
    study.drive(1, 0)                                   # after it ended: not logged
    sticks = [r for r in rows(tmp) if r["event"] == "stick"]
    assert [(float(r["stick_x"]), float(r["stick_y"])) for r in sticks] == [(0, 0), (0.5, -1.0)]
    assert sticks[1]["speed"] == str(config.DRIVE_MAX_SPEED) and sticks[1]["heading"] == "27"
    assert all(r["condition"] == "haptic" and r["maze"] for r in sticks)


# ---- slowing the Sphero while a stick command would run it into a wall ----

@pytest.mark.parametrize("condition", ["baseline", "haptic", "visual"])
def test_the_sphero_is_slowed_toward_a_wall_in_every_condition_and_not_away_from_it(rig, condition):
    study, _, _, _, spots, tmp = rig
    study.start_trial("P01", condition)
    study.tracker.mm = spots["near_wall"]
    study.tick()                                         # the camera sees it near the near wall
    study.drive(0, 1)                                    # toward that wall
    slowed = round(config.DRIVE_MAX_SPEED * config.HIT_SPEED_FACTOR)
    assert study.sphero.drives[-1] == (180, slowed) and slowed < config.DRIVE_MAX_SPEED
    assert study.speed == config.DRIVE_MAX_SPEED         # what the participant asked for is still what is judged
    study.drive(0, -1)                                   # away from it: full speed
    assert study.sphero.drives[-1] == (0, config.DRIVE_MAX_SPEED)
    study.drive(1, 0)                                    # along it: full speed
    assert study.sphero.drives[-1] == (90, config.DRIVE_MAX_SPEED)
    notes = [r["note"] for r in rows(tmp) if r["event"] == "stick"]
    assert notes == [f"slowed to {slowed}", "", ""]


def test_nothing_is_slowed_when_the_camera_cannot_see_the_sphero(rig):
    study, *_ = rig
    study.drive(0, 1)
    assert study.sphero.drives[-1] == (180, config.DRIVE_MAX_SPEED)


def test_a_factor_of_one_turns_the_slowing_off(rig, monkeypatch):
    study, _, _, _, spots, _ = rig
    monkeypatch.setattr(config, "HIT_SPEED_FACTOR", 1.0)
    study.tracker.mm = spots["near_wall"]
    study.tick()
    study.drive(0, 1)
    assert study.sphero.drives[-1] == (180, config.DRIVE_MAX_SPEED)


# ---- overlapping a wall: the only way is back out ----

@pytest.mark.parametrize("condition", ["baseline", "haptic", "visual"])
def test_while_in_a_wall_only_a_stick_pointing_away_from_it_moves_the_sphero(rig, condition):
    study, _, _, _, spots, tmp = rig
    study.start_trial("P01", condition)
    study.tracker.mm = spots["on_wall"]                   # 30 mm from the near border, overlapping it
    study.tick()
    for stick, heading in (((0, -1), 0), ((0, 1), 180), ((1, 0), 90), ((-1, 0), 270)):
        study.drive(*stick)
        moves = study.sphero.drives[-1]
        if heading == 0:                                  # away from the camera, out of the near wall
            assert moves == (0, config.DRIVE_MAX_SPEED)
        else:                                             # into it, or along it: stopped
            assert moves == (heading, 0)
    study.drive(0.7, -0.7)                                # 45 degrees from straight out: inside the cone
    assert study.sphero.drives[-1][1] == config.DRIVE_MAX_SPEED
    study.drive(0.9, -0.2)                                # nearly along the wall: outside it
    assert study.sphero.drives[-1][1] == 0
    notes = [r["note"] for r in rows(tmp) if r["event"] == "stick"]
    assert "in a wall: only away from it" in notes and "" in notes


def test_once_clear_of_the_wall_the_normal_rules_come_back(rig):
    study, _, _, _, spots, _ = rig
    study.tracker.mm = spots["near_wall"]                 # 80 mm from the wall: not overlapping
    study.tick()
    study.drive(1, 0)                                     # along it
    assert study.sphero.drives[-1] == (90, config.DRIVE_MAX_SPEED)
