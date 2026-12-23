"""Page layout of the report: IEEE style, two columns, 10 pt Times, written with python-docx (taken over from the OEL report).

Report   title, headings, text, listings, tables and figures. Every table note and the page footer carry the group stamp.
to_pdf   Word turns the .docx into a PDF and counts the pages (needs Word on this computer).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "report"))

from docx import Document                                   # noqa: E402
from docx.enum.section import WD_SECTION                    # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT              # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH               # noqa: E402
from docx.oxml import OxmlElement                           # noqa: E402
from docx.oxml.ns import qn                                 # noqa: E402
from docx.shared import Inches, Pt, RGBColor                # noqa: E402

from src.config import stamp                               # noqa: E402

STAMP = stamp()
FONT = "Times New Roman"
COL_W = 3.5          # column width in inches (IEEE: 3.5 in, 0.25 in gap)


# ----------------------------------------------------------------------------------------------
# Word helpers
# ----------------------------------------------------------------------------------------------
def set_font(run, size=10, bold=None, italic=None, name=FONT, small_caps=False):
    run.font.name = name
    run.font.size = Pt(size)
    r = run._element.get_or_add_rPr()
    rf = r.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        r.append(rf)
    for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rf.set(qn(a), name)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if small_caps:
        run.font.small_caps = True


TOKEN = re.compile(r"(<b>.*?</b>|<i>.*?</i>|<c>.*?</c>|<sub>.*?</sub>)")


def add_runs(p, txt, size=10, bold=False, italic=False):
    """Tiny inline markup: <b>bold</b> <i>italic</i> <c>code</c>."""
    for part in TOKEN.split(txt):
        if not part:
            continue
        if part.startswith("<b>"):
            set_font(p.add_run(part[3:-4]), size, bold=True, italic=italic)
        elif part.startswith("<i>"):
            set_font(p.add_run(part[3:-4]), size, bold=bold, italic=True)
        elif part.startswith("<sub>"):
            r = p.add_run(part[5:-6])
            set_font(r, size, bold=bold, italic=italic)
            r.font.subscript = True
        elif part.startswith("<c>"):
            code = re.sub(r"(?<=[/_])(?=\w)", "\u200b", part[3:-4])      # invisible break points, so long file names do not stretch a justified line
            set_font(p.add_run(code), size - 1.5, name="Courier New", bold=bold)
        else:
            set_font(p.add_run(part), size, bold=bold, italic=italic)


def fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, before=0, after=0, first=0.0, keep_next=False, line=None):
    pf = p.paragraph_format
    p.alignment = align
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.first_line_indent = Inches(first)
    pf.keep_with_next = keep_next
    pf.widow_control = True
    if line:
        pf.line_spacing = line
    return p


class Report:
    def __init__(self):
        self.doc = Document()
        self.tn = 0
        self.fn = 0
        self.sec = 0
        self.sub = 0
        self.tex = {}
        st = self.doc.styles["Normal"]
        st.font.name = FONT
        st.font.size = Pt(10)
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        self._page_setup()

    # ---- page and columns -------------------------------------------------------------------
    def _page_setup(self):
        s = self.doc.sections[0]
        s.page_width, s.page_height = Inches(8.5), Inches(11)
        s.left_margin = s.right_margin = Inches(0.625)
        s.top_margin = Inches(0.75)
        s.bottom_margin = Inches(0.85)
        s.footer_distance = Inches(0.35)
        fp = s.footer.paragraphs[0]
        fmt(fp, WD_ALIGN_PARAGRAPH.CENTER)
        set_font(fp.add_run(STAMP + "   |   page "), 7)
        self._field(fp, "PAGE")

    @staticmethod
    def _field(p, code):
        r = p.add_run()
        set_font(r, 7)
        for t, val in (("begin", None), ("instr", code), ("end", None)):
            if t == "instr":
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = val
            else:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), t)
            r._element.append(el)

    def two_columns(self):
        s = self.doc.add_section(WD_SECTION.CONTINUOUS)
        cols = s._sectPr.find(qn("w:cols"))
        if cols is None:
            cols = OxmlElement("w:cols")
            s._sectPr.append(cols)
        cols.set(qn("w:num"), "2")
        cols.set(qn("w:space"), "360")

    # ---- text blocks ------------------------------------------------------------------------
    def title_block(self, title, authors, course):
        p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 0, 6)
        set_font(p.add_run(title), 22)
        t = self.doc.add_table(rows=1, cols=len(authors))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for c, (name, cms) in zip(t.rows[0].cells, authors):
            c.width = Inches(7.25 / len(authors))
            p = fmt(c.paragraphs[0], WD_ALIGN_PARAGRAPH.CENTER)
            set_font(p.add_run(name), 11)
            p2 = fmt(c.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER)
            set_font(p2.add_run(f"CMS ID {cms}"), 9, italic=True)
        p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 4, 6)
        set_font(p.add_run(course), 9, italic=True)

    def abstract(self, txt, keywords):
        p = fmt(self.doc.add_paragraph(), after=2, first=0.0)
        add_runs(p, "<i>Abstract</i>—" + txt, 9, bold=True)
        p = fmt(self.doc.add_paragraph(), after=4)
        add_runs(p, "<i>Index Terms</i>—" + keywords, 9, bold=True)

    def h1(self, title):
        self.sec += 1
        self.sub = 0
        roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"][self.sec - 1]
        p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 7, 3, keep_next=True)
        set_font(p.add_run(f"{roman}. "), 10, small_caps=True)
        set_font(p.add_run(title), 10, small_caps=True)

    def h1_plain(self, title):
        """Unnumbered heading (Team contributions, References)."""
        p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 7, 3, keep_next=True)
        set_font(p.add_run(title), 10, small_caps=True)

    def h2(self, title):
        self.sub += 1
        p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.LEFT, 3, 2, keep_next=True)
        set_font(p.add_run(f"{chr(64 + self.sub)}. {title}"), 10, italic=True)

    def p(self, txt, first=0.17, size=10):
        fmt(self.doc.add_paragraph(), first=first, after=0)
        add_runs(self.doc.paragraphs[-1], txt, size)

    def bullets(self, items, size=10):
        for it in items:
            p = fmt(self.doc.add_paragraph(), after=1)
            p.paragraph_format.left_indent = Inches(0.15)
            p.paragraph_format.first_line_indent = Inches(-0.12)
            add_runs(p, "• " + it, size)

    def listing(self, lines):
        """Monospace block (trace excerpt), 6.5 pt."""
        for ln in lines:
            p = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.LEFT)
            p.paragraph_format.left_indent = Inches(0.05)
            set_font(p.add_run(ln), 6.5, name="Courier New")
        fmt(self.doc.add_paragraph(), after=2)

    # ---- tables -----------------------------------------------------------------------------
    def table(self, title, head, rows, source, note="", widths=None, fs=7):
        """Caption above, rule-style table, note with source and the stamp below."""
        self.tn += 1
        roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV",
                 "XVI", "XVII", "XVIII", "XIX", "XX", "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII"][self.tn - 1]
        cp = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 4, 2, keep_next=True)
        set_font(cp.add_run(f"TABLE {roman}"), 8, small_caps=False)
        cp2 = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 0, 2, keep_next=True)
        set_font(cp2.add_run(title), 8, small_caps=True)
        t = self.doc.add_table(rows=1 + len(rows), cols=len(head))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        tblPr = t._tbl.tblPr
        lay = OxmlElement("w:tblLayout")
        lay.set(qn("w:type"), "fixed")
        tblPr.append(lay)
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "bottom", "insideH"):
            e = OxmlElement(f"w:{edge}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "4")
            e.set(qn("w:color"), "808080")
            borders.append(e)
        tblPr.append(borders)
        mar = OxmlElement("w:tblCellMar")
        for side, w in (("left", 40), ("right", 40), ("top", 0), ("bottom", 0)):
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:w"), str(w))
            e.set(qn("w:type"), "dxa")
            mar.append(e)
        tblPr.append(mar)
        if widths is None:
            lens = [max(len(str(x)) for x in [head[j]] + [r[j] for r in rows]) for j in range(len(head))]
            lens = [min(max(l, 3), 30) for l in lens]
            tot = sum(lens)
            widths = [COL_W * l / tot for l in lens]
        else:
            tot = sum(widths)
            widths = [COL_W * w / tot for w in widths]
        for i, row in enumerate([head] + rows):
            tr = t.rows[i]
            trPr = tr._tr.get_or_add_trPr()
            cs = OxmlElement("w:cantSplit")
            trPr.append(cs)
            if i == 0:
                th = OxmlElement("w:tblHeader")
                trPr.append(th)
            for j, val in enumerate(row):
                c = tr.cells[j]
                c.width = Inches(widths[j])
                p = fmt(c.paragraphs[0], WD_ALIGN_PARAGRAPH.LEFT, keep_next=True)
                add_runs(p, str(val), fs, bold=(i == 0))
                if i == 0:
                    tcPr = c._tc.get_or_add_tcPr()
                    sh = OxmlElement("w:shd")
                    sh.set(qn("w:val"), "clear")
                    sh.set(qn("w:fill"), "E7E6E6")
                    tcPr.append(sh)
        np_ = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.JUSTIFY, 2, 6)
        add_runs(np_, f"{note} Source: <c>{source}</c>. {STAMP}", 6.5)
        return roman

    # ---- figures ----------------------------------------------------------------------------
    def figure(self, path: Path, caption: str, width=3.4):
        self.fn += 1
        pp = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.CENTER, 3, 1, keep_next=True)
        pp.add_run().add_picture(str(path), width=Inches(width))
        cp = fmt(self.doc.add_paragraph(), WD_ALIGN_PARAGRAPH.JUSTIFY, 0, 6)
        add_runs(cp, f"Fig. {self.fn}. {caption} (<c>{path.parent.name}/{path.name}</c>; the group stamp is inside the image.)", 7.5)
        return self.fn

    def references(self, refs):
        for i, r in enumerate(refs, 1):
            p = fmt(self.doc.add_paragraph(), after=1)
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.first_line_indent = Inches(-0.25)
            add_runs(p, f"[{i}] {r}", 7.5)

    def save(self, path: Path):
        self.doc.save(str(path))


PDF_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject Word.Application
$w.Visible = $false
try {
  $d = $w.Documents.Open('%s', $false, $true)
  $d.Repaginate()
  $pages = $d.ComputeStatistics(2)
  $d.ExportAsFixedFormat('%s', 17)
  $d.Close($false)
  Write-Output "PAGES=$pages"
} finally { $w.Quit() }
"""


def to_pdf(docx: Path, pdf: Path) -> int | None:
    """Word (COM) is the only converter on this machine; returns the page count or None."""
    scr = docx.parent / "_to_pdf.ps1"
    scr.write_text(PDF_SCRIPT % (str(docx), str(pdf)), encoding="utf-8")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(scr)],
                             capture_output=True, text=True, timeout=300)
    except Exception as e:      # noqa: BLE001
        print("PDF conversion not available:", e)
        return None
    finally:
        scr.unlink(missing_ok=True)
    m = re.search(r"PAGES=(\d+)", out.stdout)
    if not m:
        print("PDF conversion failed:", (out.stdout + out.stderr)[-400:])
        return None
    return int(m.group(1))
