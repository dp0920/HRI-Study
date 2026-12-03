from webui import config
from webui.maze_bank import load_bank


def test_there_is_one_maze_per_condition_all_the_same_size():
    bank = load_bank()
    assert [m.id for m in bank] == list(range(1, len(config.CONDITIONS) + 1))
    assert len({(m.cols, m.rows, m.k, m.entrance_col, m.exit_col) for m in bank}) == 1
    assert bank[0].cell_mm == config.STUDY_CELL_IN_SPHEROS * config.SPHERO_MM
