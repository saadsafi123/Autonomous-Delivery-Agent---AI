"""Part E (Part E) tests: the UI backend and the Streamlit app run headless with streamlit.testing.v1.AppTest (no browser, no network).

The app is run once per module; the tests change widgets in order and put them back. Every tab must show the full stamp
(all four full names and CMS IDs), parameter changes must rerun without an exception, and an infeasible setting must show a message.
"""
from pathlib import Path

import pytest

from src import config as C
from src import ui_backend as U

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
TABS = ["Route planning", "Play vs rival", "Algorithm comparison", "LLM dispatcher", "Saved results", "About"]


# ---------------------------------------------------------------- backend (no streamlit)
def test_make_config_maps_every_sidebar_value():
    p = U.default_params()
    assert U.make_config(p) == C.DEFAULT
    p.update(slip=0.35, capacity=150, one_way=False, fuel=False, fragile=False, rival_depth=3, rival_max_stay=0,
             stops=[(27, 23), (14, 24)], fragile_stop=(14, 24), return_to_depot=True)
    cfg = U.make_config(p)
    assert (cfg.slip_probability, cfg.fuel_capacity, cfg.one_way_streets, cfg.fuel_limit, cfg.fragile_enabled) == (0.35, 150, False, False, False)
    assert (cfg.rival_depth, cfg.rival_max_stay, cfg.return_to_depot, cfg.stops, cfg.fragile_stop) == (3, 0, True, ((27, 23), (14, 24)), (14, 24))
    p["fragile_stop"] = (1, 1)                                   # not one of the stops: falls back to the first stop, never crashes
    assert U.make_config(p).fragile_stop == (27, 23)


def test_param_problems_give_clear_messages():
    p = U.default_params()
    assert U.param_problems(p) == []
    assert "at least one" in U.param_problems({**p, "stops": []})[0]
    assert any("depot" in m for m in U.param_problems({**p, "stops": [C.DEFAULT.start]}))
    blocked = next((r, c) for r in range(34) for c in range(34) if C.INSTANCE.grid[r, c] == C.BLOCKED)
    assert any("blocked" in m for m in U.param_problems({**p, "stops": [blocked]}))
    assert any("single move" in m for m in U.param_problems({**p, "capacity": 2}))
    assert any("8 or fewer" in m for m in U.param_problems({**p, "stops": U.free_cells()[:9]}))
    assert U.structural(C.DEFAULT.with_(slip_probability=0.5, rival_depth=2)) == U.structural(C.DEFAULT)      # slip/rival do not change the cache key


def test_infeasible_fuel_setting_returns_a_message_not_an_exception():
    cfg = U.make_config({**U.default_params(), "capacity": 400})
    ctx, err = U.get_context_safe(cfg)
    assert ctx is None and "would not bind" in err and "switch the fuel twist off" in err


def test_backend_plans_and_draws_with_the_stamp():
    cfg = U.make_config(U.default_params())
    ctx, err = U.get_context_safe(cfg)
    assert err is None
    res = U.run_algorithm(ctx.problem, "A*", memory=False)
    assert res.solved and res.cost == 418                         # the instance optimum (CLAUDE.md)
    row = U.metrics_row(ctx.problem, res, "A*", U.HEURISTICS[0])
    assert row["status"] == "solved" and row["fuel burned"] == 359 and row["delivery order"] == "2 > 3 > 1"
    capped = U.run_algorithm(ctx.problem, "IDS", max_nodes=500, memory=False)
    assert not capped.solved and U.NOT_FINISHED in U.status_text(capped)
    prof = U.fuel_profile(ctx.problem, res.path)
    assert len(prof) == len(res.path) and prof[0][2] == cfg.fuel_capacity and min(s[2] for s in prof) >= 0
    for fig in (U.draw_grid(cfg, ctx.problem, route=res.path, agent=cfg.start, rival=(5, 5)), U.draw_fuel(ctx.problem, res.path, cfg.fuel_capacity),
                U.draw_bars([row])):
        assert C.stamp() in [t.get_text() for t in fig.texts]


# ---------------------------------------------------------------- the app, headless
@pytest.fixture(scope="module")
def at():
    from streamlit.testing.v1 import AppTest
    a = AppTest.from_file(APP, default_timeout=240)
    a.run()
    return a


def _stamp_everywhere(at):
    assert [t.label for t in at.tabs] == TABS
    banners = [e.value for e in at.info if C.stamp() in e.value]          # the stamp banner sits above the tabs: once per page
    assert len(banners) == 1, len(banners)
    for name, cms in C.MEMBERS:
        assert name in banners[0] and cms in banners[0], name


def test_app_loads_without_exception_and_every_tab_carries_the_full_stamp(at):
    assert not at.exception
    _stamp_everywhere(at)
    assert not at.error                                           # the default instance is feasible


def test_changing_slip_and_algorithm_reruns(at):
    at.sidebar.slider(key="slip").set_value(0.10).run()
    assert not at.exception and not at.error
    at.sidebar.selectbox(key="algorithm").set_value("Greedy").run()
    assert not at.exception and not at.error
    plan_text = " ".join(str(e.value) for e in at.tabs[0].success)
    assert plan_text.startswith("Solved")
    at.sidebar.selectbox(key="algorithm").set_value("A*").run()
    assert not at.exception and "cost 418" in " ".join(e.value for e in at.tabs[0].success)
    at.sidebar.slider(key="slip").set_value(C.DEFAULT.slip_probability).run()
    _stamp_everywhere(at)


def test_a_cap_shows_did_not_finish(at):
    at.sidebar.selectbox(key="algorithm").set_value("IDS").run()
    at.sidebar.number_input(key="max_nodes").set_value(1000).run()
    assert not at.exception
    assert any(U.NOT_FINISHED in w.value for w in at.tabs[0].warning)
    at.sidebar.selectbox(key="algorithm").set_value("A*").run()
    at.sidebar.number_input(key="max_nodes").set_value(150_000).run()
    assert not at.exception and not at.error


def test_infeasible_setting_shows_a_message_on_every_tab_and_reset_recovers(at):
    at.sidebar.number_input(key="capacity").set_value(400).run()
    assert not at.exception
    for tab in at.tabs[:4]:
        assert any("would not bind" in e.value for e in tab.error), tab.label
    _stamp_everywhere(at)                                         # the stamp stays on screen even when the settings are infeasible
    at.sidebar.button(key="reset").click().run()
    assert not at.exception and not at.error
    assert at.sidebar.number_input(key="capacity").value == C.DEFAULT.fuel_capacity


def test_no_stops_shows_a_message(at):
    at.sidebar.multiselect(key="stops").set_value([]).run()
    assert not at.exception and any("at least one" in e.value for e in at.tabs[0].error)
    at.sidebar.button(key="reset").click().run()
    assert not at.error


def test_play_tab_steps_through_the_episode(at):
    at.tabs[1].button(key="next").click().run()
    assert not at.exception
    assert any(m.label == "Turn" and m.value == "1" for m in at.tabs[1].metric)
    at.tabs[1].button(key="rewind").click().run()
    assert any(m.label == "Turn" and m.value == "0" for m in at.tabs[1].metric)


def test_play_panel_is_replaced_not_stacked_and_explains_the_outcome(at):
    """Autoplay must update ONE set of numbers (empty slot), not append a new set per turn; the end shows how the result is decided."""
    at.tabs[1].slider(key="speed").set_value(10)
    at.tabs[1].button(key="last").click().run()
    assert not at.exception
    assert sum(1 for m in at.tabs[1].metric if m.label == "Turn") == 1
    assert any("How the result is decided" in c.value for c in at.tabs[1].caption)
    at.tabs[1].button(key="rewind").click().run()
    at.tabs[1].button(key="play").click().run()                  # autoplay through the whole episode
    assert not at.exception
    assert sum(1 for m in at.tabs[1].metric if m.label == "Turn") == 1
    assert sum(1 for m in at.tabs[1].metric if m.label == "Slips so far") == 1
    at.tabs[1].button(key="rewind").click().run()


def test_about_tab_holds_the_instance_text_and_the_first_screen_is_short(at):
    about = " ".join(m.value for m in at.tabs[5].markdown)
    assert C.INSTANCE.instance_id in about and "fragile cargo" in about
    assert len(at.tabs) == 6 and at.tabs[5].label == "About"
    top = [m.value for m in at.markdown if not any(m is x for t in at.tabs for x in t.markdown)]
    assert not any(C.INSTANCE.instance_id in v for v in top if "Assigned instance" in v)


def test_llm_tab_replays_a_recorded_request_without_network(at):
    at.tabs[3].selectbox(key="llm_pick").select_index(1).run()
    at.tabs[3].button(key="llm_run").click().run()
    assert not at.exception
    assert any("Step 1" in str(e.label) for e in at.tabs[3].expander)
    _stamp_everywhere(at)


def test_saved_results_index_covers_every_table_and_figure_with_a_readable_title():
    """The Saved results tab groups files by Part A to E; no saved .md table or .png figure may be missing from the index."""
    from src import results_index as RI
    root = C.ROOT / "report"
    if not any((root / "figures").glob("*.png")):
        pytest.skip("report/figures is gitignored and not generated yet on this clone: run `python run_all.py` (full) first")
    for kind, folder, ext in (("tables", "tables", ".md"), ("figures", "figures", ".png")):
        indexed = {stem for _, _, stem in (RI.TABLES if kind == "tables" else RI.FIGURES)}
        on_disk = {p.stem for p in (root / folder).glob("*" + ext)}
        assert on_disk <= indexed, f"not in the index: {sorted(on_disk - indexed)}"
        assert indexed <= on_disk, f"index lists missing files: {sorted(indexed - on_disk)}"
    for _, title, stem in RI.TABLES + RI.FIGURES:
        assert not title.lower().startswith("stage") and "_" not in title and stem[0] in RI.PARTS
