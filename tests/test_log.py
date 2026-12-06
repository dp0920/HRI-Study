from webui.log import LogBus


def test_emit_prints_and_delivers(capsys):
    bus = LogBus()
    got = []
    bus.subscribe(got.append)
    bus.emit("hello", "warn")
    assert capsys.readouterr().out == "hello\n"
    assert got[-1]["text"] == "hello" and got[-1]["level"] == "warn"


def test_new_subscribers_get_recent_history():
    bus = LogBus(history=2)
    for text in "abc":
        bus.emit(text)
    got = []
    bus.subscribe(got.append)
    assert [r["text"] for r in got] == ["b", "c"]
