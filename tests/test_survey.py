import pytest

from webui.survey import Session, next_order


def test_orders_alternate_and_each_participant_counts_once():
    assert next_order([]) == 1
    assert next_order([("P1", 1)]) == 2
    assert next_order([("P1", 1), ("P1", 1)]) == 2
    assert next_order([("P1", 1), ("P2", 2)]) == 1


def test_baseline_comes_first_then_haptic_and_audio_alternate():
    plans = []
    for order in (1, 2):
        s = Session()
        s.start("P1", order)
        plans.append([(r["round"], r["study"]) for r in s.to_dict()["plan"]])
    assert plans == [[("1", "baseline"), ("2", "haptic"), ("3", "audio")],
                     [("1", "baseline"), ("2", "audio"), ("3", "haptic")]]


def test_forms_are_checked():
    s = Session()
    with pytest.raises(ValueError):
        s.row("A", {})                          # no session yet
    s.start("P1", 1)
    row, errors = s.row("A", {})
    assert row is None and "age" in errors
