"""Project Stage 10: the report builds from the saved tables, carries the stamp, and its table references point to the right tables."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "report"), str(ROOT / "report" / "project")]

from src import config as C  # noqa: E402


def test_report_builds_with_stamp_and_correct_references(tmp_path):
    import build_project_report as B
    from docx import Document
    B.build().save(tmp_path / "r.docx")
    doc = Document(str(tmp_path / "r.docx"))
    ps = [p.text for p in doc.paragraphs]
    text = "\n".join(ps)
    assert C.stamp() in text and C.stamp() in "".join(p.text for p in doc.sections[0].footer.paragraphs)
    titles = {ps[i].split()[1]: ps[i + 1].lower() for i in range(len(ps) - 1) if re.fullmatch(r"TABLE [IVX]+", ps[i])}
    assert len(titles) == len(doc.tables) - 1                                    # every table except the author block has a number
    for sentence, word in (("same value (Table", "nodes searched"), ("trip needs", ""), ("lists the constraints", "constraints of the fleet")):
        for p in ps:
            m = re.search(r"Table ([IVX]+)", p) if sentence in p else None
            if m and word:
                assert word in titles[m[1]], (sentence, m[1])
    two = re.search(r"Tables ([IVX]+) and ([IVX]+) show the two conditional", text)
    assert "congestion" in titles[two[1]] and "delay" in titles[two[2]]
    # program code or missing values must not reach the reader. Code listings (monospace, 6.5 pt) are allowed to contain braces.
    prose = "\n".join(p.text for p in doc.paragraphs if not (p.runs and p.runs[0].font.name == "Courier New"))
    cells = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    for leftover in (r"[{}]", r"\['", r"\bNone\b", r"\bnan\b"):
        assert not re.search(leftover, prose) and not re.search(leftover, cells), leftover
    for need in ("PEAS", "Explaining away", "Ethics", "Limitations", "95 % CI"):
        assert need in text
