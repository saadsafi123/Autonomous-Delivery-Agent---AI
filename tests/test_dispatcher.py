"""Project Stage 7 (Task 4): dispatcher tools, validator, agent loop, evaluator. No network: scripted answers or the committed cache."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm.keypool import LLMResponse  # noqa: E402
from src.project.dispatcher import run as R  # noqa: E402
from src.project.dispatcher import tools as T  # noqa: E402
from src.project.dispatcher.agent import CACHE_DIR, ScriptedLLM, make_pool, run_request  # noqa: E402
from src.project.dispatcher.validator import numbers_in, validate  # noqa: E402

ALL = "parcels 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 24 slot vehicle segment"


@pytest.fixture(scope="module")
def s():
    return T.Session(request_text=ALL)


def test_there_are_four_tools_and_ten_requests():
    assert T.TOOL_NAMES == ("plan_route", "simulate", "reschedule", "query_risk") and len(R.REQUESTS) == 10


@pytest.mark.parametrize("name,args,kind", [
    ("fly_drone", {}, "unknown_tool"), ("plan_route", {}, "missing_parameter"), ("plan_route", {"parcel_ids": [1], "speed": 9}, "unknown_parameter"),
    ("plan_route", {"parcel_ids": "4"}, "bad_type"), ("plan_route", {"parcel_ids": [99]}, "bad_parcel"), ("plan_route", {"parcel_ids": [1, 2, 3, 4, 5]}, "bad_combination"),
    ("plan_route", {"parcel_ids": [1], "first": [2]}, "bad_combination"), ("plan_route", {"parcel_ids": [1], "risk_aware": True}, "bad_combination"),
    ("reschedule", {"from_slot": 12}, "bad_slot"), ("reschedule", {"from_slot": 2, "vehicles_down": [5]}, "bad_vehicle"),
    ("reschedule", {"from_slot": 2, "closed_segments": [4]}, "bad_segment"), ("query_risk", {"slot": 3, "district": "harbour"}, "bad_district"),
    ("query_risk", {"slot": 3}, "bad_combination"), ("query_risk", {"slot": True, "district": "east"}, "bad_type")])
def test_validator_names_every_kind_of_mistake(s, name, args, kind):
    assert kind in [i["type"] for i in validate(name, args, s)]


def test_validator_blocks_values_nobody_mentioned_and_accepts_them_once_heard():
    s = T.Session(request_text="Vehicle one broke down, please reschedule.")
    assert numbers_in(s.heard[0]) == {1}
    call = {"from_slot": 4, "vehicles_down": [1]}
    assert [i["type"] for i in validate("reschedule", call, s)] == ["invented_value"]
    s.heard.append("The customer says: slot 4")
    assert validate("reschedule", call, s) == []


def test_plan_route_keeps_the_requested_order_and_names_suitable_vehicles(s):
    r = T.plan_route(s, [3, 8, 14], first=[14])
    assert r["delivery_order"][0] == 14 and r["vehicles_that_can_drive_it"] == [0]             # 3 and 8 are cold chain
    assert r["travel_time"] >= T.plan_route(s, [3, 8, 14])["travel_time"]


def test_reschedule_respects_the_change(s):
    r = T.reschedule(s, 4, vehicles_down=[0])
    assert "vehicle 0" not in r["schedule"] and all(s.by_pid[p].cls == "cold_chain" for p in r["no_vehicle_can_carry"])
    assert all(x["slot"] >= 5 for jobs in r["schedule"].values() for x in jobs)
    assert r["scheduled"] + len(r["cannot_be_on_time"]) + len(r["no_vehicle_can_carry"]) == r["open_parcels"]


def test_query_risk_equals_the_network(s):
    from src.project import city
    r = T.query_risk(s, 8, segment=0)
    assert r["p_delay_percent"] == round(100 * s.cond.p_delay(city.zone_of(city.segments()[0].cells[0]), 8))


def _say(text, *calls):
    return LLMResponse(text, [{"name": n, "args": a} for n, a in calls])


def test_agent_blocks_a_bad_call_and_lets_the_model_correct_it():
    req = R.REQUESTS[0]
    script = [_say("Thought: plan", ("plan_route", {"parcel_ids": [4, 9, 77]})), _say("Thought: fix", ("plan_route", {"parcel_ids": [4, 9, 21]}))]
    answer = T.plan_route(T.Session(), [4, 9, 21])["travel_time"]
    rec = run_request(req, ScriptedLLM([*script, _say(f"The trip takes {answer}.")]))
    assert len(rec.rejected) == 1 and len(rec.executed) == 1 and rec.finished and R.evaluate(req, rec)["success"]
    off = run_request(req, ScriptedLLM([*script, _say(f"The trip takes {answer}.")]), validator_on=False)
    assert len(off.executed) == 2 and not R.evaluate(req, off)["success"]                        # the bad call reached the tool


def test_evaluator_is_not_lenient():
    risk = next(r for r in R.REQUESTS if r["id"] == "p03")
    good = ("query_risk", {"district": "east", "slot": 8})
    p = T.query_risk(T.Session(), 8, district="east")["p_delay_percent"]

    def score(*script):
        return R.evaluate(risk, run_request(risk, ScriptedLLM(list(script))))
    assert score(_say("Thought: x", good), _say(f"Yes, {p}% risk."))["success"]
    assert not score(_say("Thought: x", good), _say("Yes, 12% risk."))["success"]                 # wrong figure
    assert not score(_say("Thought: x", good), _say(f"Yes, {p}% risk, about 20 minutes late."))["success"]     # invented unit
    assert not score(_say("Yes, it is risky."))["success"]                                        # no tool used
    assert not score(_say("Thought: x", ("query_risk", {"district": "south", "slot": 8})), _say(f"{p}%"))["success"]
    assert not score(_say("Thought: x", ("simulate", {})), _say("Thought: x", good), _say(f"{p}%"))["success"]


def test_committed_answers_replay_without_a_key_and_contain_none():
    pool = make_pool(live=False)
    for req in R.REQUESTS + R.PROBES:
        if req["id"] in ("p03", "p10", "x02", "x04"):
            rec = run_request(req, pool)
            assert rec.finished and rec.error is None and R.evaluate(req, rec)["success"], req["id"]
    for f in CACHE_DIR.glob("*.json"):
        assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", f.read_text(encoding="utf-8")) and "response" in json.loads(f.read_text(encoding="utf-8"))
