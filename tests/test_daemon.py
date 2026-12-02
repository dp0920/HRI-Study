import os
import re
import socket
import stat
import subprocess
import threading

import pytest

from webui import config                    # puts src/reachy on the import path
from daemon import ReachyDaemon             # src/reachy/daemon.py


def script(tmp_path, body):
    path = tmp_path / "start_daemon.sh"
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def make(tmp_path, body="exec sleep 30\n", said=None, **kw):
    """A daemon that runs a stand-in script and has no robot: every REST call is replaced."""
    d = ReachyDaemon(script=script(tmp_path, body), log_dir=tmp_path / "logs", stop_wait=1,
                     say=(said if said is not None else []).append, sleep=lambda s: None, **kw)
    d.posted = []
    d._post = d.posted.append
    d.moving = lambda: False
    d.motors_on = lambda: True
    return d


def up_after(d, looks):
    """running() says no for the first `looks` calls, then yes."""
    calls = []
    d.running = lambda: calls.append(1) or len(calls) > looks
    return d


# ---- starting and stopping ----

def test_a_daemon_that_is_already_running_is_used_and_stopped_like_one_we_started(tmp_path, monkeypatch):
    said = []
    d = make(tmp_path, said=said)
    d.running = lambda: True
    victim = subprocess.Popen(["sh", "-c", "exec sleep 60"])
    threading.Thread(target=victim.wait, daemon=True).start()   # reaped the moment it dies (a zombie still looks alive)
    monkeypatch.setattr(d, "_listening_pid", lambda: victim.pid)
    d.open()
    assert "not captured" in said[0] and d.log_path is None and not (tmp_path / "logs").exists()
    d.close()
    assert victim.poll() is not None                         # it was stopped, though we never started it


def test_it_starts_the_script_waits_for_the_daemon_and_stops_it(tmp_path):
    d = up_after(make(tmp_path, "echo hello\nexec sleep 30\n"), looks=2)
    d.open()
    proc = d._proc
    assert proc.poll() is None and d.posted == []            # up, and awake already (motors on)
    d.close()
    assert proc.poll() is not None
    assert "hello" in d.log_path.read_text()


def test_it_works_as_a_context_manager(tmp_path):
    d = up_after(make(tmp_path), looks=1)
    with d:
        proc = d._proc
        assert proc.poll() is None
    assert proc.poll() is not None


def test_every_daemon_line_is_stamped_with_the_time_in_the_participant_logs_format(tmp_path):
    d = make(tmp_path, "echo first\necho second\nexec sleep 30\n")
    d.running = lambda: d.log_path is not None and d.log_path.exists() and "second" in d.log_path.read_text()
    d.open()
    d.close()
    lines = d.log_path.read_text().splitlines()
    assert len(lines) == 2
    assert all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3} (first|second)", line) for line in lines)


def test_each_run_gets_its_own_dated_log_file(tmp_path):
    d = up_after(make(tmp_path), looks=1)
    d.open()
    d.close()
    assert d.log_path.parent == tmp_path / "logs"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d-daemon\.log", d.log_path.name)


def test_a_daemon_that_dies_stops_the_program_with_the_end_of_its_log(tmp_path):
    d = make(tmp_path, "echo boom: no robot; exit 3\n")
    d.running = lambda: False
    with pytest.raises(SystemExit) as err:
        d.open()
    assert "exit 3" in str(err.value) and "boom: no robot" in str(err.value)


def test_a_daemon_that_never_comes_up_is_stopped_and_reported(tmp_path):
    d = make(tmp_path, timeout=1.5)
    d.running = lambda: False
    with pytest.raises(SystemExit) as err:
        d.open()
    assert "did not come up" in str(err.value) and d._proc.poll() is not None


def test_closing_without_ever_opening_is_safe(tmp_path):
    d = make(tmp_path)
    d._listening_pid = lambda: None
    d.running = lambda: False
    d.close()


def test_listening_pid_finds_the_process_on_a_port_and_none_for_a_free_one(tmp_path, monkeypatch):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    monkeypatch.setattr(ReachyDaemon, "PORT", s.getsockname()[1])
    d = make(tmp_path)
    assert d._listening_pid() == os.getpid()
    s.close()
    assert d._listening_pid() is None


# ---- the robot: sleeping when the program quits, waking when it starts ----

def test_park_sends_goto_sleep_and_waits_until_the_move_is_done(tmp_path):
    said, polls = [], [True, True, False]
    d = make(tmp_path, said=said)
    d.running = lambda: True
    d.moving = lambda: polls.pop(0)
    d.park()
    assert d.posted == ["/api/move/play/goto_sleep"] and polls == []
    assert said == ["Putting the Reachy to sleep…"]


def test_park_says_so_and_does_not_try_when_the_robot_is_lost(tmp_path):
    said = []
    d = make(tmp_path, said=said)
    d.running = lambda: False
    d.park()
    assert d.posted == [] and "isn't responding" in said[0] and "USB" in said[0]


def test_park_survives_a_daemon_that_errors(tmp_path):
    said = []
    d = make(tmp_path, said=said)
    d.running = lambda: True
    d._post = lambda path: (_ for _ in ()).throw(OSError("refused"))
    d.park()
    assert "Couldn't put the Reachy to sleep" in said[-1]


def test_wake_does_nothing_when_the_motors_are_already_on(tmp_path):
    d = make(tmp_path)
    d.wake()
    assert d.posted == []


def test_wake_turns_the_motors_on_then_wakes_a_sleeping_robot_and_waits_for_the_move(tmp_path):
    said, polls = [], [True, False]
    d = make(tmp_path, said=said)
    d.motors_on = lambda: False
    d.moving = lambda: polls.pop(0)
    d.wake()
    assert d.posted == ["/api/motors/set_mode/enabled", "/api/move/play/wake_up"] and polls == []
    assert said == ["Waking the Reachy…"]


def test_wake_reports_a_daemon_that_errors_instead_of_crashing(tmp_path):
    said = []
    d = make(tmp_path, said=said)
    d.motors_on = lambda: (_ for _ in ()).throw(OSError("refused"))
    d.wake()
    assert "Couldn't wake the Reachy" in said[0]


def test_close_stops_the_daemon_even_when_putting_the_robot_to_sleep_is_cut_short(tmp_path):
    said = []
    d = up_after(make(tmp_path, said=said), looks=1)
    d.open()
    proc = d._proc
    d.park = lambda: (_ for _ in ()).throw(KeyboardInterrupt)      # a second Ctrl+C in the middle of it
    d.close()
    assert proc.poll() is not None and "KeyboardInterrupt while shutting down" in said[-1]


# ---- noticing the robot was lost ----

def test_the_watch_reports_a_lost_robot_once_and_its_return(tmp_path):
    said = []
    d = make(tmp_path)
    answers = iter([True, True, False, False, False, False, False, False, True, True, True, True])   # two looks a round

    def running():
        try:
            return next(answers)
        except StopIteration:
            d._watching.set()
            return True
    d.running = running
    d._watch(lambda m, level="info": said.append((level, m)), 0.01)
    assert [level for level, _ in said] == ["error", "info"]
    assert "stopped answering" in said[0][1] and "USB" in said[0][1] and said[1][1] == "The Reachy came back"
