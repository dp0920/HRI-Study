from webui.backends import FakeHeadDriver
from webui.log import LogBus
from webui.state import AppState


def test_emit_prints_and_delivers(capsys):
    bus = LogBus()
    got = []
    bus.subscribe(got.append)
    bus.emit("pitch = 28")
    assert capsys.readouterr().out == "pitch = 28\n"
    assert got[-1]["type"] == "log" and got[-1]["level"] == "info" and got[-1]["text"] == "pitch = 28"


def test_setup_prompts_are_printed(capsys):
    s = AppState((1920, 1080), FakeHeadDriver(), LogBus())
    s.start()
    s.handle_command("next")
    out = capsys.readouterr().out.splitlines()
    assert out == ["pitch = 26", s.aim_prompt(), s.prompt]


def test_history_capped_and_replayed():
    bus = LogBus(history=5)
    for i in range(12):
        bus.emit(f"line {i}")
    late = []
    bus.subscribe(late.append)
    assert [r["text"] for r in late] == [f"line {i}" for i in range(7, 12)]
    bus.emit("live")
    assert late[-1]["text"] == "live"


def test_unsubscribe():
    bus = LogBus()
    got = []
    bus.subscribe(got.append)
    bus.emit("a")
    bus.unsubscribe(got.append)
    bus.emit("b")
    assert [r["text"] for r in got] == ["a"]
