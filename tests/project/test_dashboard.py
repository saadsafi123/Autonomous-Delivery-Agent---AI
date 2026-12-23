"""Project Stage 8: every dashboard page starts, shows the stamp, and reacts to changed settings without an exception."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

from src import config as C  # noqa: E402
from src.project import results_index as RI  # noqa: E402

PAGES = ["Live day", "Schedule & routes", "Risk", "Rival game", "Dispatcher", "Results", "About"]


def open_page(page, **link):
    at = AppTest.from_file(str(ROOT / "app" / "control_tower.py"), default_timeout=240)
    for k, v in {"page": page, **link}.items():
        at.query_params[k] = v
    return ok(at.run())


def ok(at):
    assert not at.exception, at.exception
    assert not at.error or at.session_state["page"] == "Dispatcher", [e.value for e in at.error]
    return at


def maps(at):
    return [x.proto.srcdoc for x in at.get("iframe")]


def metrics(at):
    return {m.label: m.value for m in at.metric}


@pytest.mark.parametrize("page", PAGES)
def test_every_page_opens_with_the_stamp_and_only_its_own_content(page):
    at = open_page(page)
    assert [t.label for t in at.tabs] == PAGES
    assert sum('class="sign"' in m.value and C.stamp() in m.value for m in at.markdown) == 1
    for name, tab in zip(PAGES, at.tabs):                                           # the closed pages were not computed
        assert (len(tab.children) > 0) == (name == page), name
    assert all(C.stamp() in h for h in maps(at))
    assert len(maps(at)) == (0 if page in ("Dispatcher", "Results", "About") else 1)               # the dispatcher opens with p09: a new schedule, no trip


def test_live_day_normal_and_with_disruptions():
    at = open_page("Live day")
    assert '"V0 breaks down"' in maps(at)[0] and '"rival swarm"' in maps(at)[0]
    kind = next(b for b in at.button_group if b.label == "Kind of day")
    ok(kind.set_value("Normal day").run())
    assert '"marks":[]' in maps(at)[0] and "breaks down" not in maps(at)[0].split("const D = ")[1].split(";\n")[0]
    assert at.query_params["events"] in ("", [""])
    ok(next(b for b in at.button_group if b.label == "Kind of day").set_value("Day with disruptions").run())
    ok(next(c for c in at.checkbox if c.label.startswith("Van breaks")).uncheck().run())        # one disruption off, two stay
    assert '"S2 closed"' in maps(at)[0] and "V0 breaks down" not in maps(at)[0].split("const D = ")[1].split(";\n")[0]


def test_changed_settings_survive_another_page_and_the_link():
    at = open_page("Schedule & routes")
    assert metrics(at)["Rules broken"] == "0"
    trips = metrics(at)["Trips"]
    ok(next(n for n in at.number_input if n.label == "Parcels per van").set_value(3).run())
    assert metrics(at)["Rules broken"] == "0" and int(metrics(at)["Trips"]) > int(trips)                 # smaller vans, more trips
    assert at.query_params["cap"] in ("3", ["3"])
    again = open_page("Schedule & routes", cap="3")
    assert metrics(again)["Trips"] == metrics(at)["Trips"]
    ok(next(b for b in again.button if "Back to" in b.label).click().run())
    assert metrics(again)["Trips"] == trips and "cap" not in again.query_params


def test_an_impossible_setting_is_explained_and_a_second_bay_solves_it():
    """2 parcels per van and one bay: at most 3 + 11 trips, so 28 of 31 parcels. No schedule can exist, and the page says why."""
    at = open_page("Schedule & routes", cap="2")
    assert int(metrics(at)["Rules broken"]) > 0 and "at most 14 trips" in at.warning[0].value and "28 parcels" in at.warning[0].value and not maps(at)
    at = open_page("Schedule & routes", cap="2", bays="2")
    assert metrics(at)["Rules broken"] == "0" and not at.warning and len(maps(at)) == 1


def test_a_broken_link_falls_back_to_our_instance():
    at = open_page("Schedule & routes", day="999", cap="abc", setup="C9", bays="-4", events="x,y")
    assert metrics(at)["Rules broken"] == "0" and next(n for n in at.number_input if n.label == "Day").value == 0


def test_risk_page_offers_a_route_that_changes_and_explains_away():
    at = open_page("Risk", day="1", slot="7")
    box = next(s for s in at.selectbox if s.label.startswith("Drive to parcel"))
    assert "route changes" in box.options[0]
    ok(at.selectbox[1].select_index(1).run())
    a, b = (d.value.set_index("answer")["probability"]["yes"] for d in at.dataframe[:2])
    assert a > b                                                                    # rush hour explains the jam, so the event is less likely
    ok(at.selectbox[1].select_index(2).run())
    ok(next(s for s in at.selectbox if s.label == "weather is").select("storm").run())


def test_rival_page_ends_with_the_result_of_the_table():
    at = open_page("Rival game", game="3")
    row = at.dataframe[0].value.set_index("Driver").loc["Alpha-Beta search"]
    assert f"{row['Result'].upper()}: cost {row['Cost']:g}" in maps(at)[0]
    ok(next(b for b in at.button_group if b.label == "Our driver").set_value("Follower (waits when blocked)").run())
    assert "Follower" in maps(at)[0]


@pytest.mark.parametrize("validator", [True, False])
def test_every_saved_dispatcher_request_can_be_shown(validator):
    at = open_page("Dispatcher")
    if not validator:
        ok(at.toggle[0].set_value(False).run())
    right = 0
    for i in range(16):
        ok(next(s for s in at.selectbox if s.label == "Choose").select_index(i).run())
        assert len(at.chat_message) == 2 and not any("Gemini could not" in w.value for w in at.warning)
        assert len(maps(at)) == sum(t in (at.selectbox[0].value["id"]) for t in ("p01", "p02", "p08", "x06")) or not validator        # planned trips are drawn
        right += any("answer: right" in s.value for s in at.success)
    assert right == (14 if validator else 10)                                       # 8/10 + 6/6 with the check, 8/10 + 2/6 without (report)


def test_results_page_lists_every_saved_file():
    for kind, ext in (("tables", "md"), ("figures", "png")):
        listed = [e[2] for t in RI.TASKS for e in RI.entries(kind, t)]
        assert sorted(listed) == sorted(p.stem for p in (ROOT / "report" / "project" / kind).glob(f"*.{ext}"))
    at = open_page("Results")
    for task in RI.TASKS:
        ok(next(b for b in at.button_group if b.label == "Task").set_value(task).run())


def tab_bar(block):
    """The identity Streamlit gives to the tab bar."""
    if block.type == "tab_container":
        return block.proto.id
    return next((x for c in getattr(block, "children", {}).values() if (x := tab_bar(c))), None)


def test_a_click_on_a_tab_is_never_lost():
    """Streamlit builds the tab bar again when its `default` changes, and the click that is being handled is lost (it took two clicks to open a page)."""
    at = AppTest.from_file(str(ROOT / "app" / "control_tower.py"), default_timeout=240)
    at.query_params["page"] = "About"
    first = tab_bar(ok(at.run()).main)
    assert first
    for page in ("Results", "Rival game", "About"):
        at.session_state["page"] = page
        ok(at.run())
        assert at.query_params["page"] in (page, [page]) and len(at.tabs[PAGES.index(page)].children) > 0
        assert tab_bar(ok(at.run()).main) == first                                  # the link has changed now, the tab bar must not


def test_schedule_page_plays_the_plan_and_explains_the_trips():
    at = open_page("Schedule & routes")
    assert '"plan":true' in maps(at)[0]
    show = lambda name: ok(next(b for b in at.button_group if b.label == "Show").set_value(name).run())  # noqa: E731
    show("Timetable")
    trips = at.dataframe[0].value
    assert not maps(at) and str(len(trips)) == metrics(at)["Trips"] and (trips["Back at"] <= trips["Must be back by"]).all()
    assert sum(x.count("(") for x in trips["Parcels in driving order"]) == 31
    show("All trips on the map")
    assert '"mode":"lines"' in maps(at)[0]


def test_a_what_if_change_is_always_announced():
    at = open_page("Schedule & routes")
    assert not at.info
    at = open_page("Schedule & routes", bays="2")
    assert "2 depot bays" in at.info[0].value and "not the values of our instance" in at.info[0].value
