import ast
import inspect
import sys
import textwrap
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from oel_instance import make_instance
from src import config as C
from src import world as W
from src.twists.build import build_stack
from src.twists.graph import component
from src.twists.verify import reverse_dists

GRID = W.load_grid()
TABLE = W.cost_table()


def test_grid_comes_from_the_generator_not_hand_copied():
    _, expected = make_instance(C.CMS_IDS)
    assert GRID.shape == (34, 34) and np.array_equal(GRID, expected)


def test_cost_table_matches_instance():
    assert TABLE.tolist() == [5.0, 7.0, 8.0, 9.0]


def test_vec_and_loop_give_identical_arrays_real_grid():
    v, l = W.cost_map_vec(GRID, TABLE), W.cost_map_loop(GRID.tolist(), TABLE)
    assert v.shape == l.shape == GRID.shape and v.dtype == l.dtype
    assert np.array_equal(v, l)


@pytest.mark.parametrize("n", [1, 2, 7, 40, 100])
def test_vec_and_loop_identical_on_synthetic_grids(n):
    g = W.synthetic_grid(n)
    assert np.array_equal(W.cost_map_vec(g, TABLE), W.cost_map_loop(g.tolist(), TABLE))


def test_loop_version_accepts_rectangles_and_all_blocked():
    g = np.full((3, 5), -1, dtype=np.int8)
    assert np.array_equal(W.cost_map_vec(g, TABLE), W.cost_map_loop(g.tolist(), TABLE))
    assert np.isinf(W.cost_map_vec(g, TABLE)).all()


def test_blocked_cells_are_impassable_not_a_table_entry():
    """-1 must NOT wrap around to the last table entry (ford = 9)."""
    cm = W.cost_map_vec(GRID, TABLE)
    assert np.isinf(cm[GRID == -1]).all() and np.isfinite(cm[GRID >= 0]).all()
    assert (GRID == -1).sum() > 0


def test_each_terrain_gets_its_own_cost():
    cm = W.cost_map_vec(GRID, TABLE)
    for code, name in C.TERRAIN_NAMES.items():
        assert (cm[GRID == code] == C.INSTANCE.terrain_cost[name]).all()


def test_cost_map_agrees_with_the_twist_stack_cost():
    stack = build_stack(C.DEFAULT.with_(fuel_limit=False, one_way_streets=False))
    cm = W.cost_map_vec(GRID, TABLE)
    for cell in sorted(component(GRID, C.DEFAULT.start))[::17]:
        assert cm[cell] == stack.terrain_cost(cell)


def test_vectorised_version_has_no_python_loops():
    tree = ast.parse(textwrap.dedent(inspect.getsource(W.cost_map_vec)))
    bad = (ast.For, ast.While, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
    assert not any(isinstance(node, bad) for node in ast.walk(tree))


def test_loop_version_really_is_a_double_loop():
    tree = ast.parse(textwrap.dedent(inspect.getsource(W.cost_map_loop)))
    assert sum(isinstance(n, ast.For) for n in ast.walk(tree)) == 2


def test_synthetic_grid_is_seeded():
    assert np.array_equal(W.synthetic_grid(50), W.synthetic_grid(50))
    assert not np.array_equal(W.synthetic_grid(50), W.synthetic_grid(50, "other"))


def test_passable_mask():
    assert np.array_equal(W.passable_mask(GRID), GRID >= 0)


# ---------------- benchmark outputs ----------------
@pytest.fixture(scope="module")
def bench():
    return W.run_benchmark(sizes=(34, 64), repeats=3)


def test_benchmark_table_shape_and_speedup(bench):
    assert list(bench["cells"]) == [34 * 34, 64 * 64]
    assert "(real)" in bench["grid"][0]
    assert (bench["speedup_median"] > 1).all()           # vectorised is faster
    assert (bench[["loop_ms_median", "vec_ms_median", "loop_ms_iqr", "vec_ms_iqr"]] >= 0).all().all()


def test_benchmark_files_carry_the_stamp(bench, tmp_path, monkeypatch):
    import matplotlib.figure as mf
    texts = []
    orig = mf.Figure.savefig

    def spy(self, *a, **k):
        texts.extend(t.get_text() for t in self.texts)
        return orig(self, *a, **k)

    monkeypatch.setattr(mf.Figure, "savefig", spy)
    W.save_benchmark(bench, tmp_path)
    s = C.stamp()
    assert s in (tmp_path / "tables" / "A_world_benchmark.csv").read_text(encoding="utf8")
    assert s in (tmp_path / "tables" / "A_world_benchmark.md").read_text(encoding="utf8")
    assert s in texts                                     # stamp is drawn on the figure
    assert (tmp_path / "figures" / "A_world_benchmark.png").stat().st_size > 5000
