"""Part E (Part E) tests: the UI backend and the Streamlit app run headless with streamlit.testing.v1.AppTest (no browser, no network).

The app is run once per module; the tests change widgets in order and put them back. Every tab must show the full stamp
(all four full names and CMS IDs), parameter changes must rerun without an exception, and an infeasible setting must show a message.
"""
import json
from pathlib import Path

import pytest

from src import config as C
from src import ui_backend as U

APP = str(Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py")
TABS = ["Route planning", "Play vs rival", "Algorithm comparison", "LLM dispatcher", "Saved results", "How it works", "About"]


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


def _payload(html):
    """The JSON that city_html() put into the page."""
    return json.loads(html.split("const D = ", 1)[1].split(";\n", 1)[0])


def test_city_map_shows_exactly_the_planned_route():
    cfg = U.make_config(U.default_params())
    ctx, _ = U.get_context_safe(cfg)
    res = U.run_algorithm(ctx.problem, "A*", memory=False)
    html = U.city_html(U.city_payload(cfg, ctx.problem, U.route_frames(ctx.problem, res.path), "A* </script>", route=res.path))
    assert U.CITY_MARK not in html and html.count("</script>") == 1              # data filled in, and text in the data cannot end the script
    d = _payload(html)
    assert d["stamp"] == C.stamp() and d["title"] == "A* </script>" and d["grid"] == C.INSTANCE.grid.tolist()
    assert [f["p"] for f in d["frames"]] == [list(c) for c in res.path]
    assert (d["frames"][-1]["cost"], d["frames"][-1]["fuel"], d["costs"]) == (418, 14, [5, 7, 8, 9])
    assert len(d["one_way"]) == 314 and len(d["stations"]) == 5 and [s["fragile"] for s in d["stops"]] == [False, False, True]
    ow = ctx.problem.stack.get("one_way_streets")
    assert all((tuple(a), tuple(b)) not in ow.forbidden and (tuple(b), tuple(a)) in ow.forbidden for a, b in d["one_way"])   # arrows point the legal way


def test_city_map_plays_exactly_the_recorded_game():
    from src.sim import NaiveAgent, rival_start_for, run_episode
    cfg = U.make_config(U.default_params())
    ctx, _ = U.get_context_safe(cfg)
    start = rival_start_for(cfg, "ui:0")
    r = run_episode(cfg, NaiveAgent, start, None, "ui:0", True, trace=True)
    fr = _payload(U.city_html(U.city_payload(cfg, ctx.problem, U.episode_frames(cfg, r.trace, start), "game", game=True)))["frames"]
    assert len(fr) == r.turns + 1 and fr[0]["p"] == list(cfg.start) and fr[0]["rival"] == list(start)
    assert fr[-1]["cost"] == r.cost and fr[-1]["fuel"] == r.fuel_left and fr[-1]["replans"] == r.replans
    assert sum(f["ev"] == "slip" for f in fr) == r.slips and sum(f["ev"] == "wait" for f in fr) == r.waits
    seen = {tuple(f["p"]) for f in fr}
    assert sum(tuple(s) in seen for s in cfg.stops) == r.delivered


@pytest.mark.parametrize("home", [False, True])
def test_heuristic_steps_match_the_real_heuristic_and_never_exceed_the_cost_left(home):
    """The numbers of the 'How it works' tab: the parts add up to the h that A* uses, and h <= the true cost left at every turn."""
    from src.heuristics import OwnHeuristic
    cfg = C.DEFAULT.with_(return_to_depot=home)
    ctx, err = U.get_context_safe(cfg)
    assert err is None
    res = U.run_algorithm(ctx.problem, "A*", max_nodes=300_000, max_seconds=120, memory=False)
    steps, h = U.heuristic_steps(ctx.problem, res.path), OwnHeuristic(ctx.problem)
    assert len(steps) == res.moves + 1 and steps[0]["left"] == res.cost and steps[-1]["left"] == steps[-1]["h"] == 0
    for s, state in zip(steps, U.fuel_profile(ctx.problem, res.path)):
        assert s["h"] == h(state) <= s["left"], s
        if s["todo"]:
            assert s["h"] == max(s["nearest"][0] + s["tree"], s["farthest"][0]), s
            assert len(s["links"]) == len(s["todo"]) - 1 + home


# ---------------------------------------------------------------- the app, headless
@pytest.fixture(scope="module")
def at():
    from streamlit.testing.v1 import AppTest
    a = AppTest.from_file(APP, default_timeout=240)
    a.run()
    return a


def _stamp_everywhere(at):
    assert [t.label for t in at.tabs] == TABS
    banners = [e.value for e in at.markdown if C.stamp() in e.value]      # the sign with the stamp sits above the tabs: once per page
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


def test_play_tab_shows_one_map_and_explains_the_outcome(at):
    play = at.tabs[1]
    assert len(play.get("iframe")) == 1 and len(at.tabs[0].get("iframe")) == 1
    assert any("How the result is decided" in c.value for c in play.caption)
    box = next(e for e in play.expander if "two agents" in e.label)               # the agents explained, closed until clicked
    assert not box.proto.expanded and len(box.dataframe) == 2
    saved = box.dataframe[1].value.set_index("slip")
    assert saved.loc[0.0, "game agent"] == "12 / 5 / 13" and saved.loc[0.0, "naive follower"] == "12 / 18 / 0"
    first = {m.label: m.value for m in play.metric}
    assert first["Result"] in ("WIN", "DRAW", "LOSS")
    at.tabs[1].toggle(key="with_rival").set_value(False).run()                   # without the rival it is another game
    assert not at.exception and {m.label: m.value for m in at.tabs[1].metric} != first
    at.tabs[1].toggle(key="with_rival").set_value(True).run()
    assert {m.label: m.value for m in at.tabs[1].metric} == first                # same seed, same game


def test_about_tab_holds_the_instance_text_and_the_first_screen_is_short(at):
    about = " ".join(m.value for m in at.tabs[6].markdown)
    assert C.INSTANCE.instance_id in about and "fragile cargo" in about
    assert len(at.tabs) == 7 and at.tabs[6].label == "About"
    top = [m.value for m in at.markdown if not any(m is x for t in at.tabs for x in t.markdown)]
    assert not any(C.INSTANCE.instance_id in v for v in top if "Assigned instance" in v)


def test_how_it_works_tab_explains_the_heuristic_at_the_chosen_turn(at):
    how = at.tabs[5]
    first = {m.label: m.value for m in how.metric}
    assert first["Our guess h"] == "304" and first["True cost left"] == "418"
    how.slider[0].set_value(28).run()
    assert not at.exception
    assert {m.label: m.value for m in at.tabs[5].metric} == {"Nearest": "65", "Tree": "112", "Farthest": "135", "Our guess h": "177", "True cost left": "202"}
    boxes = at.tabs[5].expander                                                  # chart, results and algorithm table open only on a click
    assert len(boxes) == 3 and not any(b.proto.expanded for b in boxes)


def test_llm_tab_replays_a_recorded_request_without_network(at):
    def run(number):
        at.tabs[3].selectbox(key="llm_pick").select_index(number - 1).run()
        at.tabs[3].button(key="llm_run").click().run()
        assert not at.exception
        return at.tabs[3]
    tab = run(6)                                                                 # right answer, one unneeded tool: green + blue, no red
    assert any("Step 1" in str(e.label) for e in tab.expander) and any("How the LLM dispatcher works" in str(e.label) for e in tab.expander)
    assert any("cost 481, fuel 422" in m.value for m in tab.markdown)
    assert tab.success and not tab.error and any("nobody asked for" in i.value for i in tab.info)
    tab = run(9)                                                                 # wrong input name, stopped by the validator: yellow, then right
    assert tab.success and any("avoid_terrens" in w.value for w in tab.warning)
    tab = run(14)                                                                # Gemini misreads a good route: red, in plain words
    assert not tab.success and any("wrongly says" in e.value for e in tab.error)
    _stamp_everywhere(at)


def test_every_dispatcher_step_and_finding_has_a_plain_sentence():
    """All 20 recorded requests: each tool result and each scoring finding is turned into words (no raw codes, no exception)."""
    from src.llm.agent import run_request
    from src.llm.evaluate import evaluate_run
    from src.llm.keypool import ModelPool
    from src.llm.make_requests import load
    from src.llm.run import models_from_env
    pool = ModelPool(models_from_env(), None, mode="replay")
    for q in load():
        rec = run_request(q, pool, True, cfg=C.DEFAULT)
        for t in rec.trace:
            if t.get("action"):
                s = U.tool_sentence(t["action"]["name"], t["observation"])
                assert len(s) > 20 and "None" not in s and not s.startswith("The tool answered"), s
        for kind, detail in evaluate_run(q, rec)["events"]:
            assert U.event_sentence(kind, detail).startswith(("Gemini", "The route")), (q["id"], kind, detail)


def test_key_results_agree_with_their_saved_tables():
    """Every finding shown first in the Saved results tab quotes its table: the proof text must stand in the saved file."""
    from src import results_index as RI
    assert {k[0] for k in RI.KEY_RESULTS} == set(RI.PARTS)
    for part, question, finding, how, stem, proof in RI.KEY_RESULTS:
        text = (C.ROOT / "report" / "tables" / f"{stem}.md").read_text(encoding="utf-8")
        assert stem[0] == part and question.endswith("?") and finding and how and proof
        assert (stem in {s for _, _, s in RI.TABLES})
        for piece in proof:
            assert piece in text, (stem, piece)


def test_saved_results_tab_shows_key_results_first(at):
    from src import results_index as RI
    labels = [e.label for e in at.tabs[4].expander]
    for number, k in enumerate(RI.KEY_RESULTS, start=1):
        assert f"{number}. {k[1]}" in labels
    assert any(x.startswith("All saved results") for x in labels)
    assert not at.exception


def test_saved_results_index_covers_every_table_and_figure_with_a_readable_title():
    """The Saved results tab groups files by Part A to E; no saved .md table or .png figure may be missing from the index."""
    from src import results_index as RI
    root = C.ROOT / "report"
    for kind, folder, ext in (("tables", "tables", ".md"), ("figures", "figures", ".png")):
        indexed = {stem for _, _, stem in (RI.TABLES if kind == "tables" else RI.FIGURES)}
        on_disk = {p.stem for p in (root / folder).glob("*" + ext)}
        assert on_disk <= indexed, f"not in the index: {sorted(on_disk - indexed)}"
        assert indexed <= on_disk, f"index lists missing files: {sorted(indexed - on_disk)}"
    for _, title, stem in RI.TABLES + RI.FIGURES:
        assert not title.lower().startswith("stage") and "_" not in title and stem[0] in RI.PARTS
