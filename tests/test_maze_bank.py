import pytest

from webui import config
from webui.maze_bank import MAX_SHARED, load_bank, measure, shared_fraction

BANK = load_bank()


def test_there_is_one_maze_per_condition_with_ids_one_up():
    assert len(BANK) == len(config.CONDITIONS)
    assert [m.id for m in BANK] == list(range(1, len(BANK) + 1))


@pytest.mark.parametrize("item", BANK, ids=lambda m: f"maze{m.id}")
def test_every_maze_is_valid_and_its_metrics_are_the_stored_ones(item):
    item.validate()                                       # closed borders, one entrance, one exit, perfect
    maze = item.maze()
    assert maze.maze_id == item.id and maze.entrance_col == item.entrance_col and maze.exit_col == item.exit_col
    assert measure(maze) == item.metrics


def test_all_mazes_are_the_same_size_and_scale():
    assert len({(m.cols, m.rows, m.k, m.entrance_col, m.exit_col) for m in BANK}) == 1
    assert BANK[0].cell_mm == config.STUDY_CELL_IN_SPHEROS * config.SPHERO_MM


def test_mazes_differ_and_are_close_in_difficulty():
    for i, a in enumerate(BANK):
        for b in BANK[i + 1:]:
            assert shared_fraction(a.maze(), b.maze()) <= MAX_SHARED, (a.id, b.id)
    for key in ("path", "turns", "dead_ends", "decisions"):
        values = [m.metrics[key] for m in BANK]
        assert max(values) - min(values) <= max(4, 0.25 * max(values)), (key, values)


def test_a_bank_maze_is_the_same_object_every_time():
    assert BANK[0].maze().to_dict() == load_bank()[0].maze().to_dict()
