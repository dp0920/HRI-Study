import threading
import time

import numpy as np
from reachy_mini.utils.rotation import Rotation

from webui.backends import ReachyHeadDriver


class FakeMini:
    """Stands in for ReachyMini: remembers moves, and reports a pose that can be set to be wrong."""

    def __init__(self, actual_rpy=(0.0, 0.0, 0.0), move_seconds=0.0):
        self.moves = []
        self.actual_rpy = actual_rpy
        self.move_seconds = move_seconds
        self.running = 0
        self.max_running = 0
        self.follow = True

    def goto_target(self, head=None, duration=0.5, **_):
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        time.sleep(self.move_seconds)
        self.moves.append(np.array(head))
        if self.follow:
            self.actual_rpy = tuple(Rotation.from_matrix(head[:3, :3]).as_euler("xyz", degrees=True))
        self.running -= 1

    def get_current_head_pose(self):
        pose = np.eye(4)
        pose[:3, :3] = Rotation.from_euler("xyz", self.actual_rpy, degrees=True).as_matrix()
        return pose


def wait_until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


def pitch_of(pose):
    return Rotation.from_matrix(pose[:3, :3]).as_euler("xyz", degrees=True)[1]


def test_ten_quick_presses_make_one_move_at_a_time_ending_on_the_last_pitch():
    mini = FakeMini(move_seconds=0.05)
    head = ReachyHeadDriver(mini)
    for step in range(10):
        head.set_pitch(26 - 2 * step)
    assert wait_until(lambda: mini.moves and abs(pitch_of(mini.moves[-1]) - 8) < 1e-6)
    time.sleep(0.3)
    assert mini.max_running == 1                       # never two moves at once
    assert abs(pitch_of(mini.moves[-1]) - 8) < 1e-6    # the last request wins
    assert len(mini.moves) < 10                        # the ones in between were skipped
    assert head.get_pitch() == 8


def test_every_move_is_level_with_no_roll_and_no_turn():
    mini = FakeMini()
    head = ReachyHeadDriver(mini)
    head.set_pitch(12)
    assert wait_until(lambda: mini.moves)
    roll, pitch, yaw = Rotation.from_matrix(mini.moves[0][:3, :3]).as_euler("xyz", degrees=True)
    assert abs(roll) < 1e-9 and abs(yaw) < 1e-9 and abs(pitch - 12) < 1e-9


def test_a_rolled_head_is_reported_and_not_sent_again():
    warnings = []
    mini = FakeMini(actual_rpy=(-10.6, 18.3, 3.5))
    mini.follow = False                                # the head ignores the command
    head = ReachyHeadDriver(mini, warn=warnings.append)
    head.set_pitch(10)
    assert wait_until(lambda: warnings)
    assert len(mini.moves) == 1
    assert "roll -10.6" in warnings[0] and "asked 10" in warnings[0]


def test_a_head_that_settles_is_not_reported():
    warnings = []
    mini = FakeMini()
    head = ReachyHeadDriver(mini, warn=warnings.append)
    head.set_pitch(10)
    assert wait_until(lambda: mini.moves)
    time.sleep(0.4)
    assert warnings == [] and len(mini.moves) == 1


def test_a_failed_move_is_reported_and_the_driver_keeps_working():
    warnings = []
    mini = FakeMini()
    original = mini.goto_target
    calls = []

    def flaky(**kw):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("no answer")
        original(**kw)

    mini.goto_target = flaky
    head = ReachyHeadDriver(mini, warn=warnings.append)
    head.set_pitch(5)
    assert wait_until(lambda: warnings)
    head.set_pitch(6)
    assert wait_until(lambda: mini.moves)
    assert "no answer" in warnings[0]
