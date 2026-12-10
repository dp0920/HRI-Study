import csv

from webui import survey
from webui.log import LogBus
from webui.results import ResultsStore


def test_a_changed_form_keeps_the_old_columns_lined_up(tmp_path):
    store = ResultsStore(tmp_path, LogBus())
    path = store.path("A")
    path.write_text("submitted_at,participant,order,age,hand\r\nt0,P1,1,18–24,Left\r\n")
    store.save("A", {"submitted_at": "t1", "participant": "P2", "order": 2, "age": "25–34", "robots": 5})
    rows = list(csv.DictReader(open(path, newline="")))
    assert rows[0]["hand"] == "Left" and rows[1]["hand"] == ""
    assert rows[1]["age"] == "25–34" and rows[1]["robots"] == "5" and rows[0]["robots"] == ""
    assert set(survey.columns("A")) <= set(rows[0])
