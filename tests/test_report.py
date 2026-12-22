"""Part E: the report builds from the generated tables, every page carries the stamp, tables carry it in their note."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "report"))
sys.path.insert(0, str(ROOT))


def test_report_builds_and_is_stamped(tmp_path):
    import pytest
    if not any((ROOT / "report" / "figures").glob("*.png")):
        pytest.skip("report/figures is gitignored and not generated yet on this clone: run `python run_all.py` (full) first")
    import build_report as b
    from docx import Document
    R = b.build()
    out = tmp_path / "r.docx"
    R.save(out)
    doc = Document(str(out))
    assert R.tn >= 10 and R.fn >= 10
    assert b.STAMP in doc.sections[0].footer.paragraphs[0].text
    notes = [p.text for p in doc.paragraphs if p.text.startswith(("Instance facts", "Baselines are", "One cap"))]
    assert notes and all(b.STAMP in t for t in notes)
    body = "\n".join(p.text for p in doc.paragraphs)
    assert "Team Contributions".lower() in body.lower() and "PLACEHOLDER" not in body
    assert all(cms in body.split("Team Contributions", 1)[1] for _, cms in b.MEMBERS)
    assert "None" not in body and "{i}" not in body
