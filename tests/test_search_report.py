import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.search import compare as K
from src.search.problem import reduced_problem


@pytest.fixture(scope="module")
def small_report():
    q = reduced_problem(n_moves=6)
    res = K.run_all_algorithms(q, 6, caps={"max_nodes": 5000, "max_seconds": 20})
    df = pd.DataFrame(K._rows("REDUCED: test problem", res, 6))
    K.SCALING_MOVES, saved = (4, 6), K.SCALING_MOVES
    try:
        scaling = K.run_scaling()
    finally:
        K.SCALING_MOVES = saved
    return df, scaling, res


def test_all_six_algorithms_reported_with_cost_and_moves(small_report):
    df, _, res = small_report
    assert list(df["algorithm"]) == K.ORDER
    assert df["status"].eq("solved").all()
    assert df["cost"].notna().all() and df["moves"].notna().all()
    assert (df["peak_mem_kb"] > 0).all()
    assert df.loc[df["algorithm"] == "UCS", "cost_gap_pct"].iloc[0] == 0


def test_tables_and_figures_carry_the_stamp(small_report, tmp_path, monkeypatch):
    import matplotlib.figure as mf
    df, scaling, _ = small_report
    texts, orig = [], mf.Figure.savefig

    def spy(self, *a, **k):
        texts.extend(t.get_text() for t in self.texts)
        return orig(self, *a, **k)

    monkeypatch.setattr(mf.Figure, "savefig", spy)
    K.save_tables(df, scaling, tmp_path)
    K.save_figures(df, scaling, tmp_path)
    s = C.stamp()
    for name in ("B_algorithm_comparison.csv", "B_algorithm_comparison.md", "B_ids_scaling.csv"):
        assert s in (tmp_path / "tables" / name).read_text(encoding="utf8"), name
    assert texts.count(s) == 2                                   # both figures
    for name in ("B_algorithm_comparison.png", "B_ids_scaling.png"):
        assert (tmp_path / "figures" / name).stat().st_size > 5000


def test_capped_run_is_labelled_not_finished():
    q = reduced_problem(n_moves=10)
    res = K.run_all_algorithms(q, 10, caps={"max_nodes": 5, "max_seconds": 20})
    rows = K._rows("REDUCED: test", res, 10)
    capped = [r for r in rows if r["status"] == "cap_nodes"]
    assert capped and all("did not finish within cap" in r["note"] for r in capped)
