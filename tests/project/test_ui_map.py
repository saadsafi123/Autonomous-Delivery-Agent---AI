"""The animated maps show exactly what Python computed: same moves, deliveries, costs and events."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src import config as C  # noqa: E402
from src.project import api, city, parcels as P, ui_map as M  # noqa: E402
from src.project.csp import backtracking as BT  # noqa: E402
from src.project.csp.model import daily_instance  # noqa: E402
from src.project.fleet import day_sim as S  # noqa: E402
from src.project.instance import PROJECT  # noqa: E402
from src.project.risk import risk_costs  # noqa: E402


@pytest.fixture(scope="module")
def day():
    return S.run_day(0, S.C2, trace=True)


def _data(html):
    """The JSON inside a page; also checks that the page is complete."""
    assert html.count("</script>") == 1 and "/*CITY_DATA*/null" not in html and M.PAINT_MARK not in html
    return json.loads(html.split("const D = ", 1)[1].split(";\n", 1)[0])


def test_day_map_shows_exactly_the_simulated_day(day):
    d = _data(M.day_html(day, PROJECT, risk_costs.day_conditions(0)))
    n = C.INSTANCE.n
    assert d["stamp"] == C.stamp() and len(d["vans"]) == PROJECT.fleet_size and len(d["zones"]["p"]) == PROJECT.horizon_slots
    for v, van in enumerate(d["vans"]):
        assert [divmod(s[2], n) for s in van["steps"]] == [x[2] for x in day.trace if x[1] == v]
        assert [s[1] for s in van["steps"]] == [x[0] for x in day.trace if x[1] == v]
    assert sum(van["steps"][-1][5] for van in d["vans"]) == pytest.approx(day.route_cost, abs=3)            # each van's total is rounded once
    assert sum(s[6] for van in d["vans"] for s in van["steps"]) == day.interceptions
    assert {q["id"]: q["van"] for q in d["parcels"] if q["t"] is not None} == day.by_van
    assert sum(q["t"] is not None and not q["late"] for q in d["parcels"]) / len(d["parcels"]) == pytest.approx(day.on_time_rate)
    assert [t for t, _ in d["marks"]] == [round(x.slot * day.slot, 1) for x in PROJECT.disruptions]
    assert {tuple(c) for c in d["closure"]["cells"]} == set(city.segment_cells(2)) and d["lost"]["ids"] == day.unservable
    assert d["end"] >= max(x[0] for x in day.trace)


def test_rival_on_the_map_moves_along_streets_without_jumping_in_time(day):
    r, n, ct = M.day_payload(day, PROJECT)["rival"], C.INSTANCE.n, api.city()
    pos, t = r["start"], 0
    for a, b, x, y in r["moves"]:
        assert x == pos and a >= t - 0.11 and b > a and divmod(y, n) in ct.out[divmod(x, n)]
        pos, t = y, b


@pytest.mark.parametrize("setup", ["C0", "C1"])
def test_every_log_line_becomes_a_plain_sentence(setup):
    r = S.run_day(1, S.SETUPS[setup])
    for _, raw in r.events:
        text, kind = M.event_text(raw)
        assert any(__import__("re").fullmatch(p, raw) for p, *_ in M.EVENT_TEXT), raw
        assert kind in ("good", "warn", "bad", "info", "plain") and "_" not in text and text.endswith("."), text
    kinds = [M.event_text(e)[1] for _, e in r.events]
    late = sum(p in r.delivered and not r.on_time(p) for p in (q.pid for q in r.parcels))
    assert kinds.count("warn") == late and kinds.count("good") == len(r.delivered) - late


def test_a_day_without_disruptions_or_rival_has_none_on_the_map():
    r = S.run_day(0, S.Setup("quiet", csp=False, risk=False, disruptions=False, rival=False), trace=True)
    d = _data(M.day_html(r, PROJECT, dark=True))
    assert d["marks"] == [] and d["closure"] is None and d["rival"] is None and d["dark"] is True and d["lost"]["t"] is None
    with pytest.raises(ValueError):
        M.day_payload(S.DaySim(0, S.C0).result(), PROJECT)


def test_routes_map_has_every_trip_and_only_legal_streets():
    inst = daily_instance(0, PROJECT)
    sol = BT.solve(inst, near=True, max_assignments=5000, max_seconds=30)
    d = _data(M.routes_html(inst, sol.assignment, PROJECT))
    n, ct = C.INSTANCE.n, api.city()
    assert sorted(i for x in d["lines"] for i in x["ids"]) == sorted(inst.by_pid)
    for x in d["lines"]:
        cells = [divmod(c, n) for c in x["cells"]]
        assert cells[0] == cells[-1] == PROJECT.depot and all(b in ct.out[a] for a, b in zip(cells, cells[1:]))
        assert {inst.by_pid[i].dest for i in x["ids"]} <= set(cells)


def test_risk_map_shows_the_network_and_a_route_that_changes():
    """Day 1 (storm), slot 7: some routes change, and at risk-aware prices the changed route is never worse."""
    cond, found = risk_costs.day_conditions(1), 0
    for p in P.generate("daily", 1):
        d = M.risk_payload(cond, 7, p, PROJECT)
        assert d["zones"]["p"][7] == [round(cond.p_delay(z, 7), 3) for z in city.zones()]
        plain, aware = d["lines"]
        if plain["cells"] != aware["cells"]:
            found += 1
            assert aware["price"] <= plain["price"] + 1e-6 and "avoids risky zones" in d["why"]
            m = api.CostModel(risk=risk_costs.risk_layer(cond, 7, PROJECT))
            for x in (plain, aware):                                                # the price in the text is the planner's own price of the drive
                assert x["price"] == pytest.approx(sum(m.step(api.city(), divmod(c, C.INSTANCE.n)) for c in x["cells"][1:]))
        else:
            assert "no detour" in d["why"]
    assert found


def test_game_map_plays_the_recorded_game():
    from src.project.rival.drive import TUNED, play_drive
    from src.project.rival.experiments import make_game
    a, b, rival, model = make_game("ui", 0)
    log = []
    van, drv = play_drive(C.DEFAULT.with_(**TUNED), a, b, rival, C.derived_rng("project:ui:0"), model=model, log=log)
    d = _data(M.game_html(C.DEFAULT, a, b, rival, log, ("win", "ok"), "Game 0"))
    fr = d["frames"]
    assert len(fr) == van.turns + 1 and fr[0]["p"] == list(a) and fr[-1]["p"] == list(b) and fr[-1]["cost"] == van.cost
    assert sum(f["ev"] == "slip" for f in fr) == van.slips and sum(f["ev"] == "wait" for f in fr) == van.waits and fr[-1]["replans"] == drv.replans
    assert d["window"] == C.DEFAULT.window_size and any(f.get("hit") for f in fr) == (van.interceptions > 0)


def test_trip_map_has_the_cost_the_dispatcher_reports():
    from src.project.dispatcher import tools as T
    s = T.Session()
    for ids, risk_aware in (([4, 9, 21], False), ([9, 26], True)):
        obs = T.plan_route(s, ids, risk_aware=risk_aware, slot=2)
        layer = risk_costs.risk_layer(s.cond, 2, s.pcfg) if risk_aware else None
        fr = M.trip_frames(s.pcfg, s.by_pid, obs["delivery_order"], layer)
        assert fr[-1]["cost"] == pytest.approx(obs["cost"], abs=0.6) and fr[-1]["p"] == s.pcfg.depot and min(f["fuel"] for f in fr) >= 0
        assert len(_data(M.trip_html(s.pcfg, s.by_pid, obs["delivery_order"], "Trip", layer))["frames"]) == len(fr)


def test_a_rival_that_gives_up_stays_on_the_map():
    """After HUNT tries the rival gives up (D-24). It used to vanish and the van drove over the empty spot; now it is parked where it stopped."""
    from src.project.rival.drive import TUNED, play_drive
    from src.project.rival.experiments import make_game
    a, b, rival, model = make_game("ui", 0)
    log = []
    play_drive(C.DEFAULT.with_(**TUNED), a, b, rival, C.derived_rng("project:ui:0"), model=model, log=log)
    d = _data(M.game_html(C.DEFAULT, a, b, rival, log, ("win", "ok"), "Game 0"))
    fr = d["frames"]
    k = next(i for i, f in enumerate(fr) if f.get("parked"))
    assert all(f["rival"] for f in fr) and all(f.get("parked") and f["rival"] == fr[k - 1]["rival"] for f in fr[k:]) and "gives up" in d["gave_up"]
    assert all(f["p"] != f["rival"] for f in fr[:k])                                # while it hunts, the two never share a cell


def test_the_log_of_the_day_says_when_the_rival_rests(day):
    d = M.day_payload(day, PROJECT)
    awake, moves = d["rival"]["awake"], d["rival"]["moves"]
    assert [t for t, _ in awake] == sorted(t for t, _ in awake) and [on for _, on in awake] == [1 - i % 2 for i in range(len(awake))]
    for (a, on), (b, _) in zip(awake, awake[1:]):                                    # it never moves while it rests
        assert on or not any(a + 0.11 < m[0] < b - 0.11 for m in moves)
    rests = [t for t, on in awake if not on]
    assert rests and [t for t, text, _ in d["events"] if "The rival gives up" in text] == rests
    assert [t for t, *_ in d["events"]] == sorted(t for t, *_ in d["events"])


@pytest.mark.parametrize("day_no", [0, 4])
def test_the_plan_animation_keeps_every_time_of_the_schedule(day_no):
    from src.project.csp.model import evaluate_vehicle, items_by_vehicle
    inst = daily_instance(day_no, PROJECT)
    plan = BT.solve(inst, near=True, max_assignments=5000, max_seconds=30).assignment
    d = _data(M.plan_html(inst, plan, PROJECT))
    n, ct, L = C.INSTANCE.n, api.city(), inst.slot_len
    assert d["plan"] and d["rival"] is None and not d["marks"] and {q["id"]: [q["van"], q["slot"]] for q in d["parcels"]} == {p: list(v) for p, v in plan.items()}
    t_of, total = {q["id"]: q["t"] for q in d["parcels"]}, 0
    for vid, items in items_by_vehicle(plan).items():
        van, runs = d["vans"][vid], evaluate_vehicle(inst, vid, items).runs
        for r in runs:
            assert [t_of[p] for p in r.trip.order] == pytest.approx(list(r.trip.deliveries))                       # handed over exactly when the checker says
        assert [t for t, what, _ in van["phases"][1:] if what == "depot"] == pytest.approx([r.trip.back for r in runs])
        assert van["steps"][-1][5] == pytest.approx(sum(r.trip.cost for r in runs), abs=1)
        cells = [PROJECT.depot] + [divmod(s[2], n) for s in van["steps"]]
        assert all(b in ct.out[a] for a, b in zip(cells, cells[1:])) and min(s[3] for s in van["steps"]) >= 0
        assert all(a[1] <= b[0] for a, b in zip(van["steps"], van["steps"][1:]))
    assert all(q["slot"] * L <= q["t"] <= (q["slot"] + 1) * L and q["first"] <= q["slot"] <= q["last"] for q in d["parcels"])
