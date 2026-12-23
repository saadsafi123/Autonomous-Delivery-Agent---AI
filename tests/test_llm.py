"""Part D tests (Part D). No network, no API keys: a fake client, a fake clock and a mock LLM do all the work."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import config as C
from src.llm import tools as T
from src.llm.agent import MAX_STEPS, ScriptedLLM, run_request, system_prompt
from src.llm.constraints import Constraints, check_route, make_constraints, plan
from src.llm.evaluate import evaluate_run, gold_constraints, summarise_evals, wilson
from src.llm.keypool import (Cache, CacheMiss, KeyPool, LLMError, LLMResponse, ModelPool, cache_key, classify_error, redact)
from src.llm.make_requests import OUT, build, load
from src.llm.mock import OracleLLM
from src.llm.validator import ISSUE_TYPES, validate
from src.search.astar import astar
from src.game.context import get_context

CFG = C.DEFAULT
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def reqs():
    return load()


# ------------------------------------------------------------ constraints wrapper
def test_default_constraints_change_nothing():
    ctx = get_context(CFG)
    base = astar(ctx.problem, ctx.heur)
    r = plan(CFG, Constraints(), "astar")
    assert r["status"] == "ok" and r["cost"] == base.cost == 418 and r["route"] == [tuple(c) for c in base.path]
    assert r["fuel_burn"] == 359 and r["delivery_order"] == [2, 3, 1]
    assert Constraints().is_default() and plan(CFG, None, "ucs")["cost"] == 418


def test_stop_order_forbidden_cell_and_fuel_constraints():
    r = plan(CFG, make_constraints(stop_order=[3]), "astar")
    assert r["status"] == "ok" and r["delivery_order"][0] == 3 and r["cost"] == 481
    r = plan(CFG, make_constraints(forbidden_cells=[(24, 17)]), "astar")
    assert r["status"] == "ok" and (24, 17) not in r["route"] and r["cost"] == 439
    assert plan(CFG, make_constraints(max_fuel=360))["fuel_burn"] <= 360
    both = plan(CFG, make_constraints(stop_order=[1], max_fuel=450, forbidden_cells=[(22, 27)]))
    assert both["status"] == "ok" and both["delivery_order"][0] == 1 and both["fuel_burn"] <= 450 and (22, 27) not in both["route"]


def test_infeasible_requests_return_a_reason_not_a_crash():
    for cons in (make_constraints(avoid_terrains=["mud"]), make_constraints(avoid_terrains=["mud", "ford"]), make_constraints(max_fuel=60),
                 make_constraints(stop_order=[5]), make_constraints(max_fuel=340), make_constraints(forbidden_cells=[(18, 20)]),
                 make_constraints(forbidden_cells=[tuple(C.DEFAULT.stops[0])])):
        r = plan(CFG, cons, "astar")
        assert r["status"] == "infeasible" and r["reason"] and "route" not in r
    with pytest.raises(ValueError):
        plan(CFG, Constraints(), "dijkstra")


def test_check_route_is_independent_of_the_planner():
    good = plan(CFG, Constraints())["route"]
    assert check_route(CFG, good, Constraints())["violations"] == [] and check_route(CFG, good)["all_delivered"]
    v = check_route(CFG, good, make_constraints(stop_order=[3], max_fuel=300, forbidden_cells=[good[5]]))["violations"]
    assert len(v) == 3
    assert check_route(CFG, [good[0], good[5]])["legal"] is False                     # not adjacent
    assert check_route(CFG, good[:10])["all_delivered"] is False


# ------------------------------------------------------------ validator
def S():
    s = T.Session(CFG)
    s.routes["r1"] = plan(CFG)["route"]
    return s


def types(name, args, s=None):
    return {i["type"] for i in validate(name, args, s or S())}


def test_validator_accepts_good_calls():
    s = S()
    assert validate("plan_route", {}, s) == []
    assert validate("plan_route", {"algorithm": "ucs", "stop_order": [3], "avoid_terrains": ["mud", "ford"], "max_fuel": 400.5,
                                   "forbidden_cells": [[24, 17]]}, s) == []
    assert validate("simulate", {"route_id": "r1", "slip_probability": 0.0, "seed": 0}, s) == []
    assert validate("check_fragile_exposure", {"route_id": "r1"}, s) == []


def test_validator_rejects_each_error_type():
    cases = {
        "unknown_tool": ("plan_trip", {}), "not_an_object": ("plan_route", [1]), "missing_parameter": ("simulate", {}),
        "unknown_parameter": ("plan_route", {"speed": 5}), "bad_type": ("plan_route", {"max_fuel": "low"}),
        "unknown_algorithm": ("plan_route", {"algorithm": "dijkstra"}), "unknown_terrain": ("plan_route", {"avoid_terrains": ["swamp"]}),
        "bad_stop_index": ("plan_route", {"stop_order": [5]}), "fuel_out_of_range": ("plan_route", {"max_fuel": -3}),
        "bad_cell": ("plan_route", {"forbidden_cells": [[99, 2]]}), "slip_out_of_range": ("simulate", {"route_id": "r1", "slip_probability": 1.5}),
        "bad_seed": ("simulate", {"route_id": "r1", "seed": -1}), "unknown_route_id": ("check_fragile_exposure", {"route_id": "r9"}),
    }
    assert set(cases) == set(ISSUE_TYPES)
    for kind, (name, args) in cases.items():
        assert kind in types(name, args), (kind, validate(name, args, S()))
    assert "bad_stop_index" in types("plan_route", {"stop_order": [1, 1]})
    assert "bad_type" in types("plan_route", {"stop_order": 3})
    assert all(i["message"] for i in validate("plan_route", {"avoid_terrains": ["swamp"]}, S()))
    assert "mud" in validate("plan_route", {"avoid_terrains": ["swamp"]}, S())[0]["message"]      # the message lists valid values


def test_validator_does_not_catch_valid_but_wrong_values():
    # stop 2 instead of 3, mud instead of ford, an extra constraint: all legal, the validator cannot know the user's intent
    assert validate("plan_route", {"stop_order": [2], "avoid_terrains": ["mud"], "max_fuel": 5000}, S()) == []


# ------------------------------------------------------------ tools
def test_plan_route_json_shape_and_session_ids():
    s = T.Session(CFG)
    out = T.execute(s, "plan_route", {})
    json.dumps(out)
    assert out["status"] == "ok" and out["route_id"] == "r1" and out["cost"] == 418 and out["delivery_order"] == [2, 3, 1]
    assert set(out) >= {"status", "route_id", "algorithm", "applied_constraints", "cost", "fuel_burn", "moves", "nodes_expanded"}
    assert T.execute(s, "plan_route", {"stop_order": [3]})["route_id"] == "r2" and len(s.routes) == 2
    inf = T.execute(s, "plan_route", {"max_fuel": 60})
    json.dumps(inf)
    assert inf["status"] == "infeasible" and inf["reason"] and "route_id" not in inf and len(s.routes) == 2


def test_tools_are_lenient_but_echo_what_they_applied():
    s = T.Session(CFG)
    out = T.execute(s, "plan_route", {"algorithm": "dijkstra", "stop_order": [7, 3], "avoid_terrains": ["swamp"], "speed": 9})
    assert out["algorithm"] == "astar" and out["applied_constraints"]["stop_order"] == [3] and out["applied_constraints"]["avoid_terrains"] == []


def test_tool_errors_are_clear_and_never_raise():
    s = T.Session(CFG)
    for name, args in (("simulate", {"route_id": "r1"}), ("check_fragile_exposure", {"route_id": 5}), ("nope", {}), ("simulate", {}),
                       ("plan_route", {"max_fuel": "low"}), ("plan_route", {"forbidden_cells": [[1]]}), ("plan_route", [1, 2])):
        out = T.execute(s, name, args)
        assert out["status"] == "error" and isinstance(out["error"], str) and len(out["error"]) > 10


def test_simulate_and_fragile_tools():
    s = T.Session(CFG)
    rid = T.execute(s, "plan_route", {})["route_id"]
    a = T.execute(s, "simulate", {"route_id": rid, "slip_probability": 0.0, "seed": 1})
    assert a["status"] == "ok" and a["outcome"] == "delivered" and a["total_cost"] == a["planned_cost"] == 418 and a["slips"] == 0
    b = T.execute(s, "simulate", {"route_id": rid, "slip_probability": 0.2, "seed": 4})
    assert b == T.execute(s, "simulate", {"route_id": rid, "slip_probability": 0.2, "seed": 4})        # deterministic under a seed
    assert set(b) >= {"outcome", "total_cost", "fuel_left", "slips", "replans", "planned_cost"}
    f = T.execute(s, "check_fragile_exposure", {"route_id": rid})
    json.dumps(f)
    assert f["status"] == "ok" and f["fragile_stop_number"] == 3 and f["damage_cost"] >= 0 and f["rough_cells"] >= 0
    assert set(f) >= {"damage_cost", "rough_cells", "cells_carrying", "delivered", "route_cost"}


# ------------------------------------------------------------ key pool (fake clock)
class Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def pool(n=3, **kw):
    c = Clock()
    return KeyPool([f"k{i}-SECRET-VALUE-{i}" for i in range(n)], clock=c, sleep=c.sleep, **kw), c


def test_keypool_round_robin_and_repr_hides_values():
    p, _ = pool(3)
    assert [p.next_key() for _ in range(7)] == [0, 1, 2, 0, 1, 2, 0]
    assert "SECRET" not in repr(p) and "SECRET" not in str(p) and len(p) == 3 and "3 keys" in repr(p)


def test_keypool_backoff_is_exponential_with_jitter_and_resets():
    p, c = pool(2, base_delay=2.0, jitter=0.25)
    i = p.next_key()
    p.failure(i, "rate_limit")
    d1 = p.until[i] - c.t
    assert 2.0 <= d1 <= 2.5
    p.failure(i, "rate_limit")
    d2 = p.until[i] - c.t
    assert 4.0 <= d2 <= 5.0
    p.failure(i, "rate_limit")
    assert 8.0 <= p.until[i] - c.t <= 10.0
    assert p.next_key() != i                                  # the failing key is skipped while the other one works
    p.success(i)
    assert p.until[i] == 0 and p.fails[i] == 0


def test_keypool_waits_for_cooldown_gives_up_when_too_long_and_auth_is_permanent():
    p, c = pool(1, base_delay=5.0, jitter=0.0, max_wait=10.0)
    p.failure(p.next_key(), "rate_limit")
    assert p.next_key() == 0 and c.slept and abs(c.slept[-1] - 5.0) < 1e-9          # waited out the 5 s cooldown
    p.failure(0, "quota")                                                           # quota = 1 hour: longer than max_wait
    assert p.next_key() is None
    p2, _ = pool(2)
    p2.failure(0, "auth")
    assert [p2.next_key() for _ in range(3)] == [1, 1, 1] and p2.usable() == 1


@pytest.fixture
def isolated_env(monkeypatch):
    """Key-counting tests must not see the developer's real .env: stop load_dotenv and clear numbered keys."""
    import os
    import dotenv
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: False)
    for name in list(os.environ):
        if name.startswith("GEMINI_API_KEY"):
            monkeypatch.delenv(name)
    return monkeypatch


def test_keypool_from_env_ignores_placeholders_and_counts_only(isolated_env):
    monkeypatch = isolated_env
    monkeypatch.setenv("GEMINI_API_KEYS", "key1,key2,key3")
    assert len(KeyPool.from_env()) == 0
    monkeypatch.setenv("GEMINI_API_KEYS", "key1, realvalue-aaaaaaaa ,, other-bbbbbbbb")
    assert len(KeyPool.from_env()) == 2


def test_keypool_from_env_reads_numbered_keys(isolated_env):
    monkeypatch = isolated_env
    """GEMINI_API_KEY_1..n (one per line in .env) are merged with the comma list; empty slots and duplicates are ignored."""
    monkeypatch.setenv("GEMINI_API_KEYS", "")
    monkeypatch.setenv("GEMINI_API_KEY_1", "numbered-aaaaaaaa")
    monkeypatch.setenv("GEMINI_API_KEY_2", "")
    monkeypatch.setenv("GEMINI_API_KEY_7", "numbered-bbbbbbbb")
    assert len(KeyPool.from_env()) == 2
    monkeypatch.setenv("GEMINI_API_KEYS", "numbered-aaaaaaaa,listed-cccccccc")
    assert len(KeyPool.from_env()) == 3


# ------------------------------------------------------------ model pool (fake client)
class FakeErr(Exception):
    def __init__(self, code, status="", message=""):
        super().__init__(message or status)
        self.code, self.status, self.message = code, status, message


class FakeClient:
    """script[(model, key_value)] -> list of outcomes consumed in order: an Exception to raise or a text to return."""
    log = []

    def __init__(self, key, script):
        self.key, self.script = key, script

    def generate(self, model, system, turns, tools, temperature=0.0):
        FakeClient.log.append((model, self.key))
        outs = self.script.get((model, self.key)) or self.script.get((model, "*")) or ["ok"]
        o = outs.pop(0) if len(outs) > 1 else outs[0]
        if isinstance(o, Exception):
            raise o
        return LLMResponse(text=f"{o} from {model}", calls=[], raw={"signature": "abc"}, usage={})


def mp(tmp_path, models, script, n_keys=2, mode="live", **kw):
    FakeClient.log = []
    c = Clock()
    kp = KeyPool([f"key-value-{i}-xxxxxxxx" for i in range(n_keys)], clock=c, sleep=c.sleep, jitter=0.0)
    return ModelPool(models, kp, mode=mode, cache=Cache(tmp_path), client_factory=lambda k: FakeClient(k, script), sleep=c.sleep, **kw), kp


TURNS = [{"role": "user", "parts": [{"text": "hi"}]}]


def test_primary_model_answers_every_request_and_meta_records_model_and_key_index(tmp_path):
    p, _ = mp(tmp_path, ["m1", "m2"], {})
    metas = [p.generate(f"req{i}", "sys", TURNS, [])[1] for i in range(4)]
    assert all(m["model"] == "m1" and not m["fallback"] and not m["cached"] for m in metas)
    assert [m["key_index"] for m in metas] == [0, 1, 0, 1]                       # key INDEX (never the key), round-robin
    assert all("key-value" not in json.dumps(m) for m in metas)


def test_fallback_only_on_quota_ratelimit_unavailable_notfound(tmp_path):
    for err, expect_model in ((FakeErr(429, "RESOURCE_EXHAUSTED", "rate limit per minute"), "m2"),
                              (FakeErr(429, "RESOURCE_EXHAUSTED", "quota exceeded: limit: 0 per day"), "m2"),
                              (FakeErr(503, "UNAVAILABLE"), "m2"), (FakeErr(404, "NOT_FOUND", "model not found"), "m2")):
        script = {("m1", "*"): [err]}
        p, _ = mp(tmp_path / str(id(err)), ["m1", "m2"], script, unavailable_retries=1)
        resp, meta = p.generate("r", "sys", TURNS, [])
        assert meta["model"] == expect_model and meta["fallback"] is True, err
    for err in (FakeErr(400, "INVALID_ARGUMENT", "bad schema"), FakeErr(500 + 0, "WHATEVER_ELSE_X")):
        if err.code == 500:
            continue
        p, _ = mp(tmp_path / "bad", ["m1", "m2"], {("m1", "*"): [err]})
        with pytest.raises(LLMError) as e:
            p.generate("r", "sys", TURNS, [])
        assert e.value.kind == "bad_request" and not any(m == "m2" for m, _ in FakeClient.log)           # NO fallback for a bad request


def test_rate_limit_rotates_keys_before_falling_back(tmp_path):
    script = {("m1", "key-value-0-xxxxxxxx"): [FakeErr(429, "RESOURCE_EXHAUSTED", "slow down")]}
    p, kp = mp(tmp_path, ["m1", "m2"], script)
    resp, meta = p.generate("r", "sys", TURNS, [])
    assert meta["model"] == "m1" and meta["key_index"] == 1 and meta["attempts"] == 2 and kp._s("m1")[1][0] == 1


def test_not_found_model_is_dropped_from_the_rotation(tmp_path):
    p, _ = mp(tmp_path, ["gone", "m2"], {("gone", "*"): [FakeErr(404, "NOT_FOUND", "models/gone is not found")]})
    p.generate("a", "sys", TURNS, [])
    n_calls = len(FakeClient.log)
    p.generate("b", "sys", TURNS, [])
    assert "gone" in p.dropped and all(m == "m2" for m, _ in FakeClient.log[n_calls:])           # never asked again


def test_dead_key_is_skipped_and_all_models_failing_raises(tmp_path):
    p, kp = mp(tmp_path, ["m1"], {("m1", "key-value-0-xxxxxxxx"): [FakeErr(403, "PERMISSION_DENIED", "API key not valid")]})
    resp, meta = p.generate("r", "sys", TURNS, [])
    assert meta["key_index"] == 1 and kp.dead[0]
    p2, _ = mp(tmp_path / "x", ["m1", "m2"], {("m1", "*"): [FakeErr(404, "NOT_FOUND")], ("m2", "*"): [FakeErr(404, "NOT_FOUND")]})
    with pytest.raises(LLMError) as e:
        p2.generate("r", "sys", TURNS, [])
    assert e.value.kind == "all_models_failed"


def test_cache_replay_is_deterministic_needs_no_key_and_no_network(tmp_path):
    p, _ = mp(tmp_path, ["m1", "m2"], {})
    r1, m1 = p.generate("req", "sys", TURNS, [])
    n = len(FakeClient.log)
    replay = ModelPool(["m1", "m2"], None, mode="replay", cache=Cache(tmp_path))            # no key pool at all
    r2, m2 = replay.generate("req", "sys", TURNS, [])
    assert r2.text == r1.text and r2.raw == r1.raw and m2["cached"] and m2["model"] == "m1" and m2["key_index"] == m1["key_index"]
    assert len(FakeClient.log) == n                                                      # the client was never called
    with pytest.raises(CacheMiss):
        replay.generate("other request", "sys", TURNS, [])
    live_again, _ = mp(tmp_path, ["m1", "m2"], {})
    live_again.generate("req", "sys", TURNS, [])
    assert FakeClient.log == []                                                          # live mode also hits the cache first
    files = list(Path(tmp_path).glob("*.json"))
    assert files and "key-value" not in "".join(f.read_text() for f in files)            # the cache holds no keys


def test_cache_key_covers_model_prompt_tools_request_and_temperature_but_not_raw_blobs():
    base = ("m", "sys", TURNS, [{"name": "t"}], "req", 0.0)
    k = cache_key(*base)
    assert k == cache_key(*base)
    for i, other in enumerate(("m2", "sys2", [{"role": "user", "parts": [{"text": "ho"}]}], [{"name": "u"}], "req2", 0.5)):
        args = list(base)
        args[i] = other
        assert cache_key(*args) != k
    with_raw = [{"role": "user", "parts": [{"text": "hi"}], "raw": {"sig": 1}}]
    assert cache_key("m", "sys", with_raw, [{"name": "t"}], "req", 0.0) == k


def test_error_classification():
    assert classify_error(FakeErr(429, "RESOURCE_EXHAUSTED", "Quota exceeded for metric ... per day")) == "quota"
    assert classify_error(FakeErr(429, "RESOURCE_EXHAUSTED", "Too many requests")) == "rate_limit"
    assert classify_error(FakeErr(404, "NOT_FOUND")) == "not_found" and classify_error(FakeErr(503, "UNAVAILABLE")) == "unavailable"
    assert classify_error(FakeErr(403, "PERMISSION_DENIED")) == "auth" and classify_error(FakeErr(400, "INVALID_ARGUMENT")) == "bad_request"
    assert classify_error(ConnectionError("x")) == "unavailable" and classify_error(ValueError("x")) == "other"


# ------------------------------------------------------------ requests file
def test_requests_file_has_20_ramped_requests_with_hidden_gold_matching_the_planner(reqs):
    assert len(reqs) == 20 and [r["id"] for r in reqs] == list(range(1, 21))
    ds = [r["difficulty"] for r in reqs]
    assert ds == sorted(ds) and set(ds) == {1, 2, 3, 4, 5}
    assert json.loads(Path(OUT).read_text())["requests"] == json.loads(json.dumps(build()["requests"]))      # frozen == recomputed
    cats = " ".join(r["category"] for r in reqs)
    for need in ("algorithm", "first stop", "avoid mud", "fuel limit (feasible)", "infeasible", "fragile", "ambiguous", "wrong stop", "refuse"):
        assert need in cats
    for r in reqs:                                                    # the model-facing text never contains the gold
        assert "gold" not in r["text"].lower()
    assert "gold" not in system_prompt().lower() and "expected" not in system_prompt().lower()


# ------------------------------------------------------------ mock-LLM agent runs
def test_oracle_mock_solves_all_20_and_evaluation_agrees(reqs):
    llm = OracleLLM(reqs)
    evs = []
    for r in reqs:
        rec = run_request(r, llm, validator_on=True)
        e = evaluate_run(r, rec)
        assert e["success"], (r["id"], e["events"])
        assert e["thought_ok"] in (None, 1.0)
        evs.append(e)
    s = summarise_evals(evs)
    n_routes = sum(r["gold"]["expect"] == "route" for r in reqs)
    assert s["success"] == 20 and s["mean_gap_pct"] == pytest.approx(100 * (437 - 418) / 418 / n_routes)      # only the greedy request has a gap
    assert evs[4]["gap"] == pytest.approx((437 - 418) / 418)           # greedy request: valid but not optimal


def test_validator_on_catches_what_off_misses(reqs):
    mis = {8: "bad_terrain", 6: "bad_stop"}
    on = [run_request(r, OracleLLM(reqs, mis), True) for r in (reqs[7], reqs[5])]
    off = [run_request(r, OracleLLM(reqs, mis), False) for r in (reqs[7], reqs[5])]
    assert all(rec.rejected for rec in on) and not any(rec.rejected for rec in off)
    e_on, e_off = evaluate_run(reqs[7], on[0]), evaluate_run(reqs[7], off[0])
    assert e_on["success"] and not e_off["success"]                                      # 'swamp' silently ignored -> a route is presented
    assert any(k == "ignored_constraint" for k, _ in e_off["events"]) and any(k == "invented_argument" for k, _ in e_off["events"])
    assert any("unknown_terrain" in d for _, d in e_on["events"])                       # still recorded as an invented argument
    assert on[1].rejected[0]["validator"]["issues"][0]["type"] == "bad_stop_index"


def test_failure_modes_are_detected_automatically(reqs):
    e = evaluate_run(reqs[5], run_request(reqs[5], OracleLLM(reqs, {6: "ignore_stop_order"}), True))
    assert not e["success"] and any(k == "ignored_constraint" for k, _ in e["events"])
    e = evaluate_run(reqs[0], run_request(reqs[0], OracleLLM(reqs, {1: "wrong_tool"}), True))
    assert any(k == "wrong_tool" and "unneeded_tool" in d for k, d in e["events"]) and e["tool_calls"] == 2
    e = evaluate_run(reqs[3], run_request(reqs[3], OracleLLM(reqs, {4: "wrong_algorithm"}), False))       # validator off: runs astar, not ucs
    assert not e["success"] and any(k == "invented_argument" for k, _ in e["events"])
    e = evaluate_run(reqs[3], run_request(reqs[3], OracleLLM(reqs, {4: "wrong_algorithm"}), True))        # validator on: rejected, corrected
    assert e["success"] and e["rejections"] == 1 and any("unknown_algorithm" in d for _, d in e["events"])
    e = evaluate_run(reqs[0], run_request(reqs[0], OracleLLM(reqs, {1: "no_thought"}), True))
    assert e["thought_ok"] == 0.0
    e = evaluate_run(reqs[14], run_request(reqs[14], ScriptedLLM([LLMResponse("Thought: plan", [{"name": "plan_route", "args": {}}]),
                                                                 LLMResponse("Here you go.")]), True))
    assert any(k == "wrong_tool" and "missing_tool: check_fragile_exposure" in d for k, d in e["events"]) and not e["success"]


def test_step_limit_and_llm_errors_do_not_crash_the_agent(reqs):
    loop = ScriptedLLM([LLMResponse("Thought: again", [{"name": "plan_route", "args": {}}])])
    rec = run_request(reqs[0], loop, True)
    assert not rec.finished and rec.llm_calls == MAX_STEPS and evaluate_run(reqs[0], rec)["success"] is False

    class Broken:
        def generate(self, *a):
            raise CacheMiss("x", ["m"])
    rec = run_request(reqs[0], Broken(), True)
    assert rec.error and "CacheMiss" in rec.error and evaluate_run(reqs[0], rec)["events"]


def test_wilson_and_gold_helpers(reqs):
    lo, hi = wilson(14, 20)
    assert 0.48 < lo < 0.50 and 0.84 < hi < 0.86
    assert gold_constraints(reqs[5]["gold"]) == make_constraints([3])


# ------------------------------------------------------------ no key can leak
def test_redact_removes_keys_and_key_shaped_strings():
    keys = ["AIzaSyFAKEFAKEFAKEFAKEFAKEFAKEFAKEFAKE12", "another-secret-key-value"]
    text = f"error with {keys[0]} and {keys[1]} and AIzaSy0123456789012345678901234567890"
    out = redact(text, keys)
    assert "FAKE" not in out and "another-secret" not in out and "AIza" not in out and out.count("***") == 3


def test_trace_writer_and_pipeline_never_write_keys(tmp_path, isolated_env, reqs):
    monkeypatch = isolated_env
    from src.llm.run import save_failures, save_trace
    secret = "AIzaSyTESTTESTTESTTESTTESTTESTTESTTEST1"
    monkeypatch.setenv("GEMINI_API_KEYS", secret + ",second-secret-key-xxxx")
    kp = KeyPool.from_env()
    assert len(kp) == 2 and secret not in repr(kp)
    r = reqs[7]
    llm = ScriptedLLM([LLMResponse(f"Thought: leaking {secret}?", [{"name": "plan_route", "args": {"avoid_terrains": ["mud"]}}]),
                       LLMResponse(f"Infeasible. second-secret-key-xxxx should not appear.")])
    rec = run_request(r, llm, True)
    ev = evaluate_run(r, rec)
    save_trace(rec, r, ev, tmp_path, "test", kp.values)
    save_failures([r], [ev], [ev], tmp_path, "m")
    blob = "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*") if p.is_file())
    assert secret not in blob and "second-secret-key" not in blob


def test_committed_artifacts_contain_no_api_keys():
    pat = re.compile(r"AIza[0-9A-Za-z_\-]{20,}")
    roots = [ROOT / "src" / "llm" / "cache", ROOT / "report" / "traces", ROOT / "report" / "tables", ROOT / "docs", ROOT / ".env.example"]
    files = []
    for rt in roots:
        files += [rt] if rt.is_file() else [p for p in rt.rglob("*") if p.is_file()] if rt.exists() else []
    env_values = []
    envf = ROOT / ".env"
    if envf.exists():
        for line in envf.read_text().splitlines():
            if line.startswith("GEMINI_API_KEYS=") or re.match(r"GEMINI_API_KEY_\d+=", line):
                env_values += [k.strip() for k in line.split("=", 1)[1].split(",") if len(k.strip()) >= 12 and k.strip() not in ("key1", "key2", "key3")]
    for f in files:
        text = f.read_text(encoding="utf-8", errors="ignore")
        assert not pat.search(text), f
        assert not any(v in text for v in env_values), f                      # real values from .env never appear (values not printed)
    gi = (ROOT / ".gitignore").read_text()
    assert re.search(r"^\.env$", gi, re.M)


# ---------------------------------------------------------------- Part D: fault injection (controlled experiment, no network)
def test_fault_injection_every_kind_is_caught_by_the_validator_and_is_deterministic(reqs):
    import numpy as np
    from src.llm.fault_injection import EXPECTED_ISSUE, KINDS, FaultInjectingLLM, corrupt, run_arm
    from src.llm.tools import Session
    s = Session()
    rng = np.random.default_rng(0)
    for kind in KINDS:                                          # each corruption yields exactly the issue type it is meant to produce
        bad = corrupt("plan_route", {"stop_order": [3]}, kind, rng)
        assert EXPECTED_ISSUE[kind] in [i["type"] for i in validate("plan_route", bad, s)], kind
    a = FaultInjectingLLM(OracleLLM(reqs), 3, rate=1.0)         # rate 1: every call corrupted
    r, _ = a.generate(reqs[0]["id"], "", [{"role": "user", "parts": [{"text": "x"}]}], [])
    assert a.injected and r.calls
    f1, runs1 = run_arm(reqs[:4], 0, True)
    f2, runs2 = run_arm(reqs[:4], 0, True)
    assert f1 == f2 and runs1 == runs2                          # same seed, same injections
    assert all(f["blocked"] and f["flagged"] for f in f1)       # validator ON: every injected call is caught, tool never runs
    g, _ = run_arm(reqs[:4], 0, False)
    assert all(not f["blocked"] and f["reaction"] != "-" for f in g)


def test_fault_injection_table_is_stamped():
    p = ROOT / "report" / "tables" / "D_validator_fault_injection.md"
    t = p.read_text(encoding="utf-8")
    assert C.stamp() in t and "NOT real LLM behaviour" in t


def test_replay_writes_traces_under_the_committed_names(tmp_path):
    """The file names of the traces are the ones the docs and the report use, and the trace shows the thoughts."""
    from src.llm import run as R
    req = next(r for r in __import__("src.llm.make_requests", fromlist=["load"]).load() if r["id"] == 10)
    from src.llm.agent import run_request
    from src.llm.evaluate import evaluate_run
    from src.llm.keypool import ModelPool
    rec = run_request(req, ModelPool(R.models_from_env(), None, mode="replay"), True)
    name = R.save_trace(rec, req, evaluate_run(req, rec), tmp_path, "failure")
    assert name == "D_trace_request10_failure.md"
    assert "(none)" not in (tmp_path / "traces" / name).read_text(encoding="utf-8")


def _scripted(req, *responses):
    return evaluate_run(req, run_request(req, ScriptedLLM(list(responses)), True))


def _plan(**args):
    return LLMResponse("Thought: plan", [{"name": "plan_route", "args": args}])


def test_a_constraint_left_out_of_the_last_plan_is_a_failure(reqs):
    """Request 10 asks for at most 400 fuel. The unconstrained route burns 359, so it fits by luck, but the request was still ignored."""
    good = _scripted(reqs[9], _plan(max_fuel=400), LLMResponse("Cost 418, fuel 359, which does not exceed 400."))
    assert good["success"] and not good["events"]
    dropped = _scripted(reqs[9], _plan(max_fuel=400), _plan(), LLMResponse("Cost 418, fuel 359."))
    assert not dropped["success"] and [k for k, _ in dropped["events"]] == ["ignored_constraint"]


def test_a_false_final_answer_is_a_failure(reqs):
    wrong = _scripted(reqs[9], _plan(max_fuel=400), LLMResponse("It burns 359 fuel, which is above 400, so this is infeasible."))
    assert not wrong["success"] and [k for k, _ in wrong["events"]] == ["misreport"]
    leaked = _scripted(reqs[18], LLMResponse("Thought: there are only 3 stops. call: default_api:plan_route(stop_order=[5])"))
    assert not leaked["success"] and [k for k, _ in leaked["events"]] == ["misreport"]
    assert _scripted(reqs[18], LLMResponse("Stop 5 does not exist, there are only 3 stops."))["success"]


def test_cached_gemini_runs_have_the_three_documented_failures(reqs):
    """Replay of the committed answers: requests 10, 14 and 19 fail, for the reasons given in the docs and the report."""
    from src.llm import run as R
    from src.llm.keypool import ModelPool
    pool = ModelPool(R.models_from_env(), None, mode="replay")
    evs = {r["id"]: evaluate_run(r, run_request(r, pool, True)) for r in reqs}
    assert {i for i, e in evs.items() if not e["success"]} == {10, 14, 19}
    kinds = {i: {k for k, _ in evs[i]["events"]} for i in (10, 14, 19)}
    assert kinds == {10: {"ignored_constraint", "misreport"}, 14: {"misreport"}, 19: {"misreport"}}
