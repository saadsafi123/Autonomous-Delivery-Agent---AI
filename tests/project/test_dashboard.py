"""Project Stage 8: the dashboard starts, shows the stamp and every tab, and reacts to a changed parameter without an exception."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src import config as C  # noqa: E402


def test_dashboard_runs_and_survives_a_live_change():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app" / "control_tower.py"), default_timeout=240).run()
    assert not at.exception, at.exception
    assert any(C.stamp() in x.value for x in at.info)
    assert [t.label for t in at.tabs] == ["Overview", "Map & routes", "Schedule", "Risk", "Rival", "Day simulation", "Dispatcher", "Saved results"]
    assert next(m.value for m in at.metric if m.label == "Rules broken") == "0"
    before = next(m.value for m in at.metric if m.label == "No van can carry")
    at.sidebar.multiselect[0].set_value([])                       # a normal day
    at.run()
    assert not at.exception, at.exception
    after = {m.label: m.value for m in at.metric}
    assert int(before) > 0 and after["No van can carry"] == "0" and after["Reschedules"] == "0"
