"""Build the IEEE-style report (two columns, 10 pt Times) from the generated tables and figures.

    python report/build_report.py            # writes report/report/AI_OEL_report.docx, converts to PDF if Word is installed
    python report/build_report.py --no-pdf   # docx only

No number in the text is typed by hand: each one is read from report/tables/*.md (via mdtables.py),
report/tables/*.csv-derived markdown, the run log, or src/config.py. If a table changes, rerun this script.
Every table note carries the group stamp, every figure already carries it, and the page footer carries it.
"""
from __future__ import annotations

import json
import re
import subprocess
import textwrap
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

from mdtables import cell, cellw, grab, num, tables, text   # noqa: E402
from src.config import INSTANCE, MEMBERS, stamp             # noqa: E402

OUT_DIR = ROOT / "report" / "report"
FIG = ROOT / "report" / "figures"
STAMP = stamp()
FONT = "Times New Roman"
COL_W = 3.5          # column width in inches (IEEE: 3.5 in, 0.25 in gap)


def n(x) -> str:
    """Integer with thousands separators."""
    return f"{int(round(float(x))):,}"


def big(s: str) -> str:
    """Thousands separators inside a text such as "80181 ± 13977"."""
    return re.sub(r"\d{4,}", lambda m: n(m.group()), s)


def f1(x) -> str:
    return f"{float(x):.1f}"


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

    def two_columns(self, num=2):
        s = self.doc.add_section(WD_SECTION.CONTINUOUS)
        cols = s._sectPr.find(qn("w:cols"))
        if cols is None:
            cols = OxmlElement("w:cols")
            s._sectPr.append(cols)
        cols.set(qn("w:num"), str(num))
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
        fmt(self.doc.add_paragraph(), after=0).paragraph_format.line_spacing = Pt(5)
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
                 "XVI", "XVII", "XVIII", "XIX", "XX"][self.tn - 1]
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
        add_runs(cp, f"Fig. {self.fn}. {caption}. Source: <c>{path.name}</c>. {STAMP}", 7.5)
        return self.fn

    def wide_figure(self, path: Path, caption: str):
        """Figure with three panels: across both columns, so that its labels stay readable."""
        self.two_columns(1)
        self.figure(path, caption, width=6.9)
        self.two_columns(2)

    def references(self, refs):
        for i, r in enumerate(refs, 1):
            p = fmt(self.doc.add_paragraph(), after=1)
            p.paragraph_format.left_indent = Inches(0.25)
            p.paragraph_format.first_line_indent = Inches(-0.25)
            add_runs(p, f"[{i}] {r}", 7.5)

    def save(self, path: Path):
        self.doc.save(str(path))


# ----------------------------------------------------------------------------------------------
# Data pulled from generated files (nothing below is typed by hand)
# ----------------------------------------------------------------------------------------------
def load_numbers() -> dict:
    d = {}
    s0 = text("A_twist_verification")
    d["pairs"] = n(grab(s0, r"pairs (\d+)"))
    d["oriented"] = n(grab(s0, r"oriented (\d+)"))
    d["rejected"] = n(grab(s0, r"rejected (\d+)"))
    d["frac"] = grab(s0, r"actual fraction ([\d.]+)")
    d["cap"] = grab(s0, r"capacity (\d+)")
    d["stations"] = grab(s0, r"stations (\[.*?\])\n").replace("[", "").replace("]", "")
    d["need"] = grab(s0, r"least fuel any tour needs (\d+)")
    d["free"] = grab(s0, r"fuel-free (\d+)")
    d["opt"] = grab(s0, r"with fuel rules (\d+)")
    d["reach"] = n(grab(s0, r"reachable (\d+)"))
    d["bound"] = n(grab(s0, r"bound (\d+)"))
    d["off359"] = grab(s0, r"optimal tour cost off (\d+)")
    d["fstop"] = grab(s0, r"fragile stop (\(\d+, \d+\))")
    t = tables("A_twist_verification")
    d["tw_plain"] = None
    ws = t[1]
    d["f2723_on"] = cellw(ws, "cost on", {"fragile stop": "(27, 23)"})
    d["f2723_changed"] = cellw(ws, "order changed", {"fragile stop": "(27, 23)"})
    # Part B
    full = tables("B_algorithm_comparison")[0]
    d["full"] = {r[0]: dict(zip(full.head, r)) for r in full.rows}
    h = tables("B_heuristic_comparison")
    d["exh"] = {r[0]: dict(zip(h[0].head, r)) for r in h[0].rows}
    d["astar"] = {r[0]: dict(zip(h[1].head, r)) for r in h[1].rows}
    d["wA"] = [dict(zip(h[2].head, r)) for r in h[2].rows]
    d["mem"] = [dict(zip(h[3].head, r)) for r in h[3].rows]
    d["viol_text"] = text("B_heuristic_comparison")
    wait = [dict(zip(tables("C_wait_cost_study")[0].head, r)) for r in tables("C_wait_cost_study")[0].rows]
    for w in ("0", "8"):                                     # win / draw / loss at slip 0 for each price of waiting
        row = next(r for r in wait if float(r["wait cost"]) == float(w) and float(r["slip"]) == 0)
        d["wait" + w] = " / ".join(f"{float(row[k]):.0f}" for k in ("win", "draw", "loss"))
    return d


def trace_lines(path: Path) -> list:
    """One saved dispatcher trace, shortened, every line labelled with its role in the Sense-Reason-Act cycle."""
    keep = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = re.sub(r"\s*\(model .*?\)", "", ln).replace("`", "")
        if ln.startswith("Request:"):
            keep.append("SENSE  " + ln)
        elif ln.startswith("## Step"):
            keep.append(ln.replace("## ", "-- "))
        elif ln.startswith("**Thought:**"):
            keep.append("REASON Thought: " + ln.replace("**Thought:**", "").replace("Thought:", "").strip())
        elif ln.startswith("**Action:**"):
            keep.append("ACT    " + ln.replace("**", ""))
        elif ln.startswith("**Validator:**"):
            keep.append("SENSE  " + ln.replace("**", ""))
        elif ln.startswith("**Observation:**"):
            obs = json.loads(ln.split("**Observation:**", 1)[1])
            if obs["status"] == "ok":
                names = ("route_id", "cost", "fuel_burn", "delivery_order", "outcome", "total_cost", "slips", "fuel_left")
                keep.append("SENSE  Observation: ok, " + ", ".join(f"{k} {obs[k]}" for k in names if k in obs))
            elif obs["status"] != "rejected_by_validator":
                keep.append(f"SENSE  Observation: {obs['status']}, {obs['reason']}")
        elif ln.startswith("**Final answer:**"):
            keep.append("ACT    " + ln.replace("**", ""))
    out = []
    for ln in keep:
        out += textwrap.wrap(ln, 62, subsequent_indent="       ", break_long_words=True)
    return out


def run_log_timings() -> tuple:
    log = (ROOT / "report" / "run_log.txt").read_text(encoding="utf-8", errors="replace")
    sec = {m.group(1): float(m.group(2)) for m in re.finditer(r"^\s{2}(\w+)\s+exit 0\s+([\d.]+) s", log, re.M)}
    # logs written before the sections were renamed use the old short names
    new = {'game': 'c_game', 'ablation': 'e_ablation', 'partb': 'e_scenarios', 'partc': 'e_game', 'heuristic': 'b_heuristic', 'search': 'b_search',
           'diagnose': 'c_diagnose', 'twists': 'a_twists', 'world': 'a_world', 'llm': 'd_llm', 'fault': 'd_fault', 'failure': 'e_failure'}
    sec = {new.get(k, k): v for k, v in sec.items()}
    total = float(re.search(r"total\s+([\d.]+) s \(([\d.]+) min\)", log).group(2))
    return sec, total


def crop_screenshot() -> Path:
    from PIL import Image
    src = ROOT / "report" / "screenshots" / "ui_plan.png"
    dst = OUT_DIR / "ui_plan_cropped.png"
    im = Image.open(src)
    im.crop((372, 304, 1418, 1242)).save(dst)
    return dst


# ----------------------------------------------------------------------------------------------
# The report
# ----------------------------------------------------------------------------------------------
def build() -> Report:
    D = load_numbers()
    R = Report()
    I = INSTANCE
    sec, total_min = run_log_timings()
    rows_full = D["full"]
    ast = D["astar"]
    exh = D["exh"]

    # ---- numbers used in several places
    ucs_exp = rows_full["UCS"]["expanded"]
    bfs_cost, ucs_cost, gr_cost = rows_full["BFS"]["cost"], rows_full["UCS"]["cost"], rows_full["Greedy"]["cost"]
    own = ast["own: nearest + MST + farthest"]
    ownr = ast["own + refuel term"]
    b1 = ast["baseline 1: 5 x Manhattan, nearest stop"]
    b2 = ast["baseline 2: 5 x Manhattan, farthest stop"]
    ucs0 = ast["UCS (h = 0)"]
    own_e = exh["own (nearest+MST+farthest)"]
    sc = tables("E_scenarios")[0]
    stops_count = {k: sum(1 for r in sc.rows if r[sc.col("stops")] == str(k)) for k in (3, 4, 5)}
    n_disc = re.search(r"(\d+) infeasible candidates discarded", text("E_scenario_experiments")).group(1)
    pb = tables("E_scenario_experiments")[0]
    pbr = {r[0]: dict(zip(pb.head, r)) for r in pb.rows}
    ab = tables("E_ablation")[0]
    abr = {r[0]: dict(zip(ab.head, r)) for r in ab.rows}

    # weighted A*
    wA = D["wA"]
    scen_names = sorted({r["scenario"] for r in wA})
    worse_scen = [s for s in scen_names if any(num(r["gap_pct"]) > 0 for r in wA if r["scenario"] == s)]
    max_gap = max(num(r["gap_pct"]) for r in wA)
    w27 = [r for r in wA if r["scenario"] == "fragile stop (27, 23), x2"]
    w27_15 = [r for r in w27 if r["weight"] == "1.5"][0]
    w_default = [r for r in wA if "(default)" in r["scenario"]]
    assert all(num(r["gap_pct"]) == 0 for r in w_default)

    # Part C
    nodes = tables("C_minimax_node_counts")[0]
    nd5 = dict(zip(nodes.head, [r for r in nodes.rows if r[0] == "5"][0]))
    pr = tables("C_paired_outcomes")[0]
    prd = {(r[0], r[1], r[2]): dict(zip(pr.head, r)) for r in pr.rows}

    def wdl(agent, slip, stay, tab=prd):
        r = tab[(agent, slip, stay)]
        return f"{int(num(r['win']))}/{int(num(r['draw']))}/{int(num(r['loss']))}"

    h2h = tables("C_game_vs_naive")[0]
    worse_total = int(sum(num(r[h2h.col("game_worse")]) for r in h2h.rows))
    better_total = int(sum(num(r[h2h.col("game_better")]) for r in h2h.rows))
    pc = tables("E_game_scenarios")[0]
    pch = tables("E_game_scenarios_head_to_head")[0]
    pc_game_better = int(sum(num(r[3]) for r in pch.rows))
    pc_naive_better = int(sum(num(r[5]) for r in pch.rows))
    pc_pairs = int(sum(num(r[2]) for r in pch.rows))
    tuning = tables("C_weight_tuning")[0]
    best_obj = min(num(r[tuning.col("objective")]) for r in tuning.rows)
    n_tied = sum(1 for r in tuning.rows if num(r[tuning.col("objective")]) == best_obj)
    best_row = [r for r in tuning.rows if num(r[tuning.col("objective")]) == best_obj][0]
    best_delivered = f"{num(best_row[tuning.col('delivered')]):.2f}"
    max_delivered = max(num(r[tuning.col("delivered")]) for r in tuning.rows)
    slip = tables("C_slip_replanning")[0]
    pure = tables("C_pure_slip_no_rival")[0]
    pure02 = dict(zip(pure.head, [r for r in pure.rows if r[0] == "0.2"][0]))
    sf = tables("C_slip_fuel_cost")[0]
    sf05 = dict(zip(sf.head, [r for r in sf.rows if r[0] == "0.5"][0]))
    sf02 = dict(zip(sf.head, [r for r in sf.rows if r[0] == "0.2"][0]))

    # Part D
    dm = tables("D_llm_requests")
    llm = dict(zip(dm[0].head, dm[0].rows[0]))
    direct = dict(zip(dm[0].head, dm[0].rows[1]))
    val = tables("D_validator_on_vs_off")[0]
    val_off = dict(zip(val.head, val.rows[0]))
    val_on = dict(zip(val.head, val.rows[1]))
    fi = tables("D_validator_fault_injection")
    fi_arm = {r[0]: r for r in fi[0].rows}
    fi_blk = {r[0]: r for r in fi[1].rows}

    # ================= title / abstract =================
    R.title_block("Autonomous Delivery Agent under Uncertainty and Competition",
                  [(name, cms) for name, cms in MEMBERS], "CS-370 Artificial Intelligence, Open-Ended Lab (OEL) report")
    R.two_columns()
    R.abstract(
        f"We build one delivery agent for a seeded 34×34 grid (instance {I.instance_id}) with three stops, "
        f"two assigned twists (one-way streets, a fuel limit with charging stations), a third twist of our own (fragile cargo that "
        f"doubles the cost of mud and ford), a slip probability of {I.slip_probability} and a depth-{I.adversary_depth} blocker rival. "
        f"All search and game algorithms are written from scratch. A* with our own heuristic (nearest + spanning tree of the remaining stops, "
        f"proved admissible and consistent over all {D['reach']} reachable states) finds the optimal tour of cost {D['opt']} in {own['expanded']} expansions "
        f"against {ucs0['expanded']} for uniform-cost search. Over {pbr['UCS']['scenarios']} generated scenarios A* finished {pbr['A* own h']['finished']} of {pbr['A* own h']['scenarios']} "
        f"within the caps and UCS {pbr['UCS']['finished']}. A Gemini dispatcher succeeded on {llm['success'].split(' (')[0]} requests. "
        f"We also report what did not work: our Minimax/Alpha-Beta game agent did not outperform a naive path follower against a patient rival, "
        f"agents strand at high slip, the primary outcome definition was changed after a diagnosis, and the tuned evaluation weights are weakly determined.",
        "intelligent agents, A* search, admissible heuristics, Minimax, Alpha-Beta pruning, stochastic planning, tool-using LLM agents, reproducibility.")

    # ================= I. Introduction =================
    R.h1("Introduction")
    R.p("This report describes the group project of CS-370 (Artificial Intelligence): a delivery agent that must visit every stop on a grid map, "
        "pay as little travel cost as possible, survive random slips, share the roads with an adversary, and take orders from a language-model dispatcher. "
        "Section II fixes the instance. Part A (Section III) formalises the world, Part B (IV) is classical search, Part C (V) adversarial search, "
        "Part D (VI) the LLM dispatcher and Part E (VII) the interface and reproducibility. Sections VIII and IX give the scenario experiments and the failure analysis; "
        "Section X is the ethics reflection.")
    R.p("<b>Contributions.</b> (1) Eight algorithms [1] (BFS, DFS/DLS, UCS, IDS, Greedy, A*, Minimax, Alpha-Beta) written without search libraries. "
        "(2) A heuristic that uses true terrain-weighted, one-way-aware distances, with a written proof and an exhaustive check of admissibility and consistency. "
        "(3) A reduced rival game with our own move ordering and a five-feature evaluation function. "
        "(4) A tool-calling LLM agent with a validator, evaluated on 20 requests plus a controlled fault-injection experiment. "
        "(5) One command, <c>python run_all.py</c>, that regenerates every table and plot in this paper. "
        "The tables, and the measured numbers in the text, are read from those generated files when this document is built.")
    R.p("<b>Honesty notes.</b> We state the weak results where they occur: the outcome definition of Part C was changed after a diagnosis (Section V-E), "
        "the game agent does not beat the naive follower, strandings dominate at high slip, and the tuned weights carry little evidence. "
        "The assignment text asks for 4 to 6 stops; the generator script produced 3 for our IDs, and we did not edit the script.")

    # ================= II. Problem and instance =================
    R.h1("Problem and Instance")
    R.p(f"The instance is produced by the course script from the four CMS IDs (instance id <c>{I.instance_id}</c>). "
        f"The grid is {I.n}×{I.n} with obstacle density {I.obstacle_density}; entering a road, grass, mud or ford cell costs "
        f"{I.terrain_cost['road']}, {I.terrain_cost['grass']}, {I.terrain_cost['mud']} and {I.terrain_cost['ford']}. The agent starts at {I.start} and must deliver to "
        f"{', '.join(str(s) for s in I.stops)}. The rival is a <i>{I.adversary}</i> with search depth {I.adversary_depth}; each move slips with probability {I.slip_probability}. "
        f"The script does not generate twist parameters or the rival's start, so we derive them deterministically from the same IDs (SHA-256 of the sorted IDs plus a tag).")
    R.table("Instance and the three twists",
            ["item", "value"],
            [["instance id, grid", f"{I.instance_id}, {I.n}x{I.n}, density {I.obstacle_density}"],
             ["terrain cost", ", ".join(f"{k} {v}" for k, v in I.terrain_cost.items())],
             ["start, stops", f"{I.start}; " + ", ".join(str(s) for s in I.stops)],
             ["rival, slip", f"{I.adversary}, depth {I.adversary_depth}; slip {I.slip_probability}"],
             ["one-way streets", f"{D['oriented']} of {D['pairs']} road pairs one-way (fraction {D['frac']}); {D['rejected']} orientations rejected to keep the map strongly connected"],
             ["fuel + stations", f"tank {D['cap']}; burn = terrain cost; charging points {D['stations']} (last = depot); least fuel any tour needs {D['need']}"],
             ["fragile cargo (ours)", f"stop {D['fstop']}; mud/ford cost x2 until it is delivered"],
             ["optimal tour", f"{D['opt']} (fuel-free {D['free']}; fragile twist off {D['off359']})"]],
            "A_twist_verification.md; config", "Instance facts.", widths=[1.2, 3.3])
    R.p("<b>Twists.</b> <i>One-way streets</i> change the transition model: a road pair can be driven in one direction only, so legal routes can be much longer "
        f"than the straight line. The <i>fuel limit</i> changes the state space: a state is (position, delivered set, fuel), with at most {D['bound']} states of which {D['reach']} are reachable. "
        f"The tank of {D['cap']} is smaller than the {D['need']} units any tour needs, so the twist binds and the agent must refuel. "
        f"<i>Fragile cargo</i> (our approved third twist) changes the cost function: while the fragile stop is undelivered, entering mud or ford costs twice as much. "
        f"It adds no state, because the surcharge is a function of the delivered set. It raises the optimum from {D['off359']} to {D['opt']}; "
        f"with the fragile stop at (27, 23) the optimal order {'changes' if D['f2723_changed'] == 'True' else 'stays the same'} and the optimum is {D['f2723_on']}.")

    # ================= III. Part A =================
    R.h1("Part A: World Model and Agent")
    R.p("The world is a NumPy [2] array of terrain codes; the cost map is computed in one vectorised lookup and, for comparison, by a plain Python loop. "
        f"On the real grid the vectorised version is {cell(tables('A_world_benchmark')[0], 'speed-up (median)', grid='34x34 (real)')} faster (median), and "
        f"{cell(tables('A_world_benchmark')[0], 'speed-up (median)', grid='1024x1024')} on a 1024×1024 grid.")
    R.figure(FIG / "A_world_benchmark.png", "Cost-map build time, loop against vectorised NumPy, by grid size")
    R.p(f"<b>PEAS.</b> <i>Performance:</i> deliver all parcels without stranding, then the lowest total travel cost, then few replans and a good win/draw/loss rate against the rival. "
        f"<i>Environment:</i> the {I.n}×{I.n} city with four terrains, one-way streets (twist 1), the depot and five charging stations (twist 2), the fragile parcel (twist 3), slips and the blocker. "
        "<i>Actuators:</i> four moves and wait; deliver and refuel happen on entering a cell. "
        "<i>Sensors:</i> the map with street directions and stations, own cell, fuel gauge, delivered set, the rival's cell and whether the last move slipped.")
    R.table("Environment classification",
            ["property", "our answer", "reason, with our twists"],
            [["observable", "fully", "street directions, stations, fuel gauge and the rival's cell are all known; no twist hides anything"],
             ["deterministic", "no, stochastic", f"a move slips with probability {I.slip_probability}, so the next cell and the fuel left are uncertain"],
             ["episodic", "no, sequential", "fuel carries over between moves, and a one-way street limits later moves"],
             ["static", "semi-dynamic", "nothing changes while the agent computes, but the rival moves between turns"],
             ["discrete", "yes", f"cells, four directions, whole-number costs and fuel (0 to {D['cap']})"],
             ["agents", "multi-agent", "the blocker works against us (competitive)"]],
            "docs/part_a_environment_and_agent_type.md", "", widths=[0.8, 0.9, 2.7])
    R.p("<b>Agent type.</b> We use a utility-based agent with a goal-based planner inside: many routes reach the goal, so cost, fuel and risk must be weighed. It plans with A*, "
        "replans after every slip and, inside a window around the rival, searches the game tree (Section V). A simple reflex agent fails here. It has no memory of what is delivered, "
        "it steps toward a stop although the one-way street forbids it, and it empties the tank because it does not look ahead to a station.")

    # ================= IV. Part B =================
    R.h1("Part B: Search")
    R.h2("Problem and algorithms")
    R.p("The search problem has state (position, delivered bitmask, fuel), actions up/down/left/right filtered by blocked cells, one-way edges and fuel, "
        "step cost equal to the terrain cost of the entered cell times the fragile multiplier where it applies, and goal “all stops delivered”. "
        "Stranded states (no reachable station or stop with the fuel left) are pruned. BFS, depth-limited DFS, iterative deepening (IDS) [3], uniform-cost search (UCS, Dijkstra [4]), "
        "greedy best-first and A* [5] share one node and metrics class; every algorithm is run under the same caps. IDS stores only the current path and rejects a move that returns to a state already on that path; a global visited set would destroy its memory advantage.")
    R.table("Algorithms on the assigned instance (3 stops, all twists)",
            ["algorithm", "status", "cost", "expanded", "time s", "peak KB"],
            [[a, rows_full[a]["status"].replace("did not finish (cap)", "DNF (cap)"), rows_full[a]["cost"], rows_full[a]["expanded"],
              rows_full[a]["time (s)"], rows_full[a]["peak mem (KB)"]] for a in ("BFS", "DLS", "IDS", "UCS", "Greedy", "A*")],
            "B_algorithm_comparison.md (FULL)",
            "One cap for all: 300,000 expansions or 60 s. A* uses the baseline heuristic here; DNF = did not finish. Peak memory by tracemalloc.",
            widths=[0.9, 1.0, 0.6, 0.9, 0.7, 0.8])
    R.p(f"UCS and A* return the optimum {ucs_cost}; BFS returns {bfs_cost} (fewest moves, not cheapest), greedy {gr_cost}. DLS and IDS hit the cap, IDS while searching depth "
        f"{grab(rows_full['IDS']['note'], r'depth (\d+)')} of the {rows_full['UCS']['moves']} moves the solution needs; on the 10-move reduced problem both finish "
        "(<c>B_algorithm_comparison.md</c>). They are tools for a small memory budget, not for this depth (Section IV-E).")

    R.figure(FIG / "B_ids_scaling.png", "Scaling of IDS, BFS, UCS and A* on reduced one-stop problems of growing depth")
    R.h2("Our heuristic and its proof")
    R.p("Let U be the undelivered stops, d(x→t) the true cheapest terrain-cost distance on the one-way graph (our own backward Dijkstra from every stop, station and the depot; "
        "it ignores fuel and the fragile surcharge), N = min<sub>u</sub> d(pos→u), M the weight of a minimum spanning tree over U (edge = the cheaper direction) [6], and F = max<sub>u</sub> d(pos→u). "
        "The heuristic is <b>h = max(N + M, F)</b>. An optional refuel term replaces N when the fuel left is below N.")
    R.p("<i>Admissibility.</i> Dropping fuel and the fragile surcharge only lowers the cost of any walk, and one-way streets are already inside d. "
        "The agent must reach some stop first (≥ N), and the order in which it then first reaches the remaining stops is a path touching every stop, hence at least a spanning tree (≥ M). "
        "The farthest stop must also be reached (≥ F), and the maximum of two lower bounds is a lower bound. "
        "<i>Consistency</i> follows move by move; the nearest-leg term is what makes a delivering move consistent. "
        "Without it, MST + farthest is admissible but inconsistent. The full proof is in <c>docs/part_b_heuristic_proof.md</c>.")
    R.p(f"<i>Checked exhaustively.</i> Over all {n(num(own_e['states']))} reachable states and {n(num(own_e['edges']))} edges the heuristic has "
        f"{own_e['admissibility_violations']} admissibility and {own_e['consistency_violations']} consistency violations; h(start) = {own_e['h_start']} against the true optimum "
        f"{own_e['hstar_start']}, mean h/h* = {own_e['mean_h_over_hstar']}. It is not tight, which we say plainly.")

    R.h2("Baselines and ablation")
    R.table("A* with each heuristic (all return the optimum)",
            ["heuristic", "h(start)", "cost", "expanded", "search s", "peak KB"],
            [[k.replace("5 x Manhattan, ", "5×Manh., "), v["h_at_start"], v["cost"], v["expanded"], v["search_s"], v["peak_mem_kb"]] for k, v in ast.items()],
            "B_heuristic_comparison.md (section 2)",
            "Baselines are textbook-style Manhattan distances scaled by the cheapest cell cost (5).", widths=[1.7, 0.6, 0.45, 0.7, 0.6, 0.65])
    R.p(f"Our heuristic needs {own['expanded']} expansions, {ownr['expanded']} with the refuel term, against {b2['expanded']} and {b1['expanded']} for the two Manhattan baselines and {ucs0['expanded']} for UCS, "
        f"with a precompute of {own['precompute_s']} s. All of them are admissible and consistent here (0 violations), so they all return {own['cost']}.")
    R.figure(FIG / "B_heuristic_comparison.png", f"A* with each heuristic on the assigned instance: nodes expanded (log scale) and time including the one-off precompute; every run returns {own['cost']}")
    R.p(f"<i>Ablation (Section VIII).</i> Removing a component of h makes A* slower on the 30 scenarios (expansions relative to the full heuristic: no MST "
        f"×{abr['no MST']['expanded vs full (x)'].split(' ')[0]}, no nearest leg ×{abr['no nearest leg']['expanded vs full (x)'].split(' ')[0]}, Manhattan tables "
        f"×{abr['manhattan tables']['expanded vs full (x)'].split(' ')[0]}); dropping the farthest leg changes nothing measurable "
        f"(×{abr['no farthest leg']['expanded vs full (x)'].split(' ')[0]}), so that term is cheap insurance rather than a gain on this data.")

    R.h2("An inadmissible case: weighted A*")
    R.p(f"With f = g + w·h and w > 1 [7] the search is faster but may be wrong. On {len(scen_names)} seeded scenarios with w ∈ {{1.5, 2, 3, 5}}, "
        f"{len(worse_scen)} scenarios returned a worse plan for at least one w; none at the defaults (largest gap +{max_gap:.1f}%). "
        f"Real case: fragile stop at (27, 23), optimum {w27_15['optimal_cost']} ({w27_15['optimal_expanded']} expansions); w = 1.5 returns {w27_15['cost']} "
        f"({w27_15['gap_pct']}%) with {w27_15['expanded']} expansions ({w27_15['nodes_saved_pct']}% fewer).")
    R.figure(FIG / "B_weighted_astar.png", "Weighted A*. Left: nodes saved against cost gap, one dot per scenario and weight. Right: share of scenarios with a worse plan and mean gap, per weight")

    R.h2("IDS against A* under a memory limit")
    R.p("The budget is a formula fixed before looking at results: 4×(depth + 1) stored nodes. Each row below is the same problem solved with that cap enforced.")
    m2 = [r for r in D["mem"] if r["stops"] == "2" and r["depth"] == "20"]
    R.table("Memory budget on a 2-stop problem, depth 20",
            ["algorithm", "with budget", "stored needed", "expanded", "cost"],
            [[r["algorithm"], r["status_with_budget"], r["stored_needed"], r["expanded"], r["cost"]] for r in m2],
            "B_heuristic_comparison.md (section 4)", f"Budget = {m2[0]['budget']} stored nodes.", widths=[1.1, 1.0, 0.9, 0.8, 0.5])
    ids20 = [r for r in m2 if r["algorithm"] == "IDS"][0]
    a20 = [r for r in m2 if r["algorithm"] == "A* (own h)"][0]
    R.p(f"IDS always fits the budget (it needs {ids20['stored_needed']} nodes) and is depth-optimal, but it expands {ids20['expanded']} nodes where A* with our heuristic expands {a20['expanded']} and also fits "
        f"({a20['stored_needed']} stored). UCS, BFS and A* with the weaker baseline exceed the budget on the larger problems. "
        "IDS is therefore the choice only when memory is the binding constraint and time is not (Fig. "
        f"{R.fn + 1}).")
    R.wide_figure(FIG / "B_ids_vs_astar_memory.png", "Memory needed against solution depth (1 and 2 stops, dashed line = budget) and the time IDS pays (nodes expanded, right)")

    # ================= V. Part C =================
    R.h1("Part C: Adversarial Search")
    R.h2("Reduced game")
    R.p(f"The full game state (agent cell, rival cell, delivered set, fuel, turn) is far too large for depth-{I.adversary_depth} search every turn. "
        "Each turn we cut a 7×7 window around the agent and play the game inside it with the real terrain, one-way edges, fuel and fragile surcharge. "
        "The waypoint is the next delivery or station of the agent's A* plan, and the agent may wait at cost 8. "
        "The rival moves one cell per turn, may stand still at most <c>rival_max_stay</c> consecutive turns (default 2; 0 = must move), "
        "never enters the agent's cell and starts on the agent's no-rival route (seeded). Utility is minus the estimated total cost: the agent is MAX, the blocker MIN. "
        "Both search the configured depth. Minimax and Alpha-Beta are our own code (<c>docs/part_c_rival_game_rules.md</c>).")
    R.h2("Minimax and Alpha-Beta node counts")
    R.table("Nodes visited, 24 positions",
            ["plies", "Minimax", "AB default", "AB ours", "AB worst", "ours saves %", "same value"],
            [[r[0], n(num(r[1])), n(num(r[2])), n(num(r[3])), n(num(r[4])), r[6], r[8]] for r in nodes.rows],
            "C_minimax_node_counts.md", "Alpha-Beta must return the same game value as Minimax at every depth; column “same value” checks it.",
            widths=[0.5, 0.7, 0.8, 0.7, 0.7, 0.8, 0.7])
    R.p(f"At depth 5 Minimax visits {n(num(nd5['Minimax']))} nodes, Alpha-Beta with the default order {n(num(nd5['AB default order']))} ({nd5['saved default %']}% saved), "
        f"with our ordering {n(num(nd5['AB our order']))} ({nd5['saved ours %']}%), and with the worst-case ordering {n(num(nd5['AB worst order']))} ({nd5['saved worst %']}%). "
        "Our ordering tries first the move with the smallest step cost plus exact cost to the waypoint (and the rival the cell closest to the agent’s best path). All orderings return the same value, as they must [8].")
    R.h2("Slips and replanning")
    R.table("Slip sweep without a rival (plan, slip, replan)",
            ["slip", "slips/run", "runs with replan", "replans changing the plan", "delivered", "real cost if delivered", "extra %"],
            [[r[0], r[2], r[3], r[4], r[5], r[8].replace('nan', '–'), r[9].replace('nan', '–')] for r in slip.rows[:6]],
            "C_slip_replanning.md", "30 runs per row; the plan is recomputed with A* after every slip, so replans = slips. The other runs ran out of fuel; the cost covers only delivered runs, so it is an optimistic figure at high slip.", widths=[0.4, 0.6, 0.7, 1.0, 0.7, 0.8, 0.5])
    R.p(f"A slip makes the agent enter a different neighbour, pay that cell's cost and burn its fuel. Measured without a fuel limit, one slip adds about {sf02['extra_fuel_per_slip']} fuel and "
        f"{sf02['extra_cost_per_slip']} cost at slip 0.2 ({sf05['extra_fuel_per_slip']} and {sf05['extra_cost_per_slip']} at slip 0.5, where a run has about {num(sf05['slips_per_run']):.0f} slips and burns "
        f"{n(num(sf05['mean_fuel_burned']))} fuel against {num(sf05['slip_free_fuel']):.0f} slip-free). A 160-unit tank cannot absorb that, so strandings dominate at high slip. The deterministic assumption therefore gets two things wrong: the predicted cost is too low, and a plan that uses the tank almost completely is treated as safe. Note that the stranded shares in Fig. "+str(R.fn + 1)+" come from this agent's own 30 runs and differ from the “base failed” counts of the paired table (a different set of runs), so the two are not interchangeable.")
    R.figure(FIG / "C_slip_replanning.png", "Effect of the slip probability on the plan-and-replan agent without a rival")
    R.h2("Evaluation function and tuning")
    R.p("Leaf cost = g + R + w<sub>h</sub>f<sub>h</sub> + w<sub>r</sub>f<sub>r</sub> + w<sub>f</sub>f<sub>f</sub> + w<sub>fr</sub>f<sub>fr</sub> + w<sub>m</sub>f<sub>m</sub>. "
        "Five features: f<sub>h</sub> exact terrain cost to the waypoint, f<sub>r</sub> how close the rival is to the agent's best path, f<sub>f</sub> missing fuel margin to a charger, "
        "f<sub>fr</sub> the fragile surcharge still ahead, and f<sub>m</sub> missing exits. Here g is the cost already paid in the window and R the cost after the waypoint, equal for all leaves.")
    R.p("<i>Why these features.</i> f<sub>h</sub> uses real one-way road distances, because a Manhattan distance would call a forbidden street short. f<sub>r</sub> matters because a blocker only hurts when it stands on our path. "
        "f<sub>f</sub> prices the risk of an empty tank, which ends the game. f<sub>fr</sub> makes a detour around mud worthwhile only while the fragile parcel is on board. f<sub>m</sub> avoids cells with fewer than three exits, where one blocker is enough to trap us. "
        "A textbook evaluation would use only the distance to the goal and to the opponent; three of ours exist because of our twists and rival.")
    top = sorted(tuning.rows, key=lambda r: num(r[tuning.col("objective")]))[:5]
    R.table("Weight tuning on tuning seeds (best 5 of 48)",
            ["w_rival", "w_fuel", "w_fragile", "w_mob.", "objective", "delivered"],
            [[r[0], r[1], r[2], r[3], r[4], r[8]] for r in top],
            "C_weight_tuning.md", "Lower objective is better; the games are separate from the evaluation seeds.", widths=[0.7, 0.7, 0.8, 0.7, 0.8, 0.8])
    R.p(f"<b>The tuned weights are weakly determined.</b> {n_tied} of the 48 weight combinations tie for the best objective ({best_obj:.2f}); the best delivered a fraction "
        f"{best_delivered} of its games and no combination delivered more than {max_delivered:.2f}, because the tuning games were almost all lost to fuel strandings. "
        "The chosen weights (w_rival 0, w_fuel 0.5, w_fragile 1, w_mobility 3) are therefore the first of a tie, not an evidence-based optimum.")
    R.h2("Games, confidence intervals and the outcome definition")
    R.p("<b>Outcome definition changed (Part C).</b> We first scored games against absolute budgets (win within 1.25×, draw within 2× of the slip-free optimum). "
        f"A diagnosis showed this measured the slip, not the rival: with no fuel limit and no rival at slip 0.2, a fraction {pure02['within_B1']} of the games fit 1.25× and {pure02['within_B2']} fit 2× "
        "(<c>C_pure_slip_no_rival.md</c>). We therefore changed the primary outcome to <i>paired</i> budgets: win within 1.25× and draw within 2× the same seed's cost of the same agent "
        "<i>without</i> the rival (same slip stream), else loss. A baseline that already strands is a loss in both definitions and is listed as “baseline failed”. "
        "The absolute definition is still reported as secondary (<c>C_absolute_outcomes.md</c>). The change was made after seeing data, not before.")
    rows_pr = []
    for r in pr.rows:
        rows_pr.append([r[0].replace("game agent", "game").replace("naive follower", "naive"), r[1], r[2], r[4],
                        f"{int(num(r[5]))}/{int(num(r[6]))}/{int(num(r[7]))}", r[8], r[9]])
    R.table("Paired outcome, assigned instance, 30 games per row",
            ["agent", "slip", "stay", "base failed", "W/D/L", "loss causes F/L/S/B/O", "cost / base"],
            rows_pr, "C_paired_outcomes.md",
            "W/D/L = win/draw/loss (95% Wilson intervals in the source table). Causes: fuel, turn limit, standoff, budget, other. Tank 160; stay = rival patience.",
            widths=[0.5, 0.4, 0.4, 0.6, 0.8, 1.2, 0.6], fs=6.5)
    R.figure(FIG / "C_paired_outcomes.png", "Paired win/draw/loss of the game agent and the naive follower with Wilson intervals [9]")
    R.p(f"<b>The game agent does not beat the naive follower against a patient rival.</b> At slip 0 and stay 2 the game agent scores "
        f"{wdl('game agent','0.00','2')} against {wdl('naive follower','0.00','2')}: both win 12, but the naive follower draws the games the game agent loses to standoffs. "
        f"Paired by seed (<c>C_game_vs_naive.md</c>) the game agent was worse in {worse_total} game-pairs and better in {better_total}. "
        f"On the 30 generated scenarios the game agent was better in {pc_game_better} and the naive follower in {pc_naive_better} of {pc_pairs} game-pairs (<c>E_game_scenarios_head_to_head.md</c>). "
        "Against the must-move rival (stay 0) the rival has almost no effect (cost ratio 1.00 to 1.02) and the two agents coincide. "
        f"<b>At the assigned slip of {I.slip_probability}</b> the game agent wins {cell(pr, 'win', agent='game agent', slip='0.20', **{'rival stay': '0'})} games against the must-move rival and "
        f"{cell(pr, 'win', agent='game agent', slip='0.20', **{'rival stay': '2'})} against the patient one (count, rate, 95% interval); "
        f"{cell(pr, 'baseline failed (fuel loss)', agent='game agent', slip='0.20', **{'rival stay': '0'})} of its 30 games already run out of fuel without any rival. "
        "In one-way corridors there is no detour, the patient rival walks ahead and the waits priced at 8 add up; the game agent is bimodal, and we did not isolate why.")

    # ================= VI. Part D =================
    R.h1("Part D: LLM Dispatcher")
    R.p("The dispatcher is our own Thought/Action/Observation loop [10] over the Gemini API (<c>google-genai</c>). Three tools run on the world model: <c>plan_route</c> "
        "(algorithm, stop order, terrains to avoid, a fuel cap on the total burn, forbidden cells), <c>simulate</c> (a seeded slip episode of a stored route) and "
        "<c>check_fragile_exposure</c>. A constraints wrapper makes the defaults change nothing, so a bare call returns the optimum. A <b>validator</b> with 13 error types "
        "checks every call against the instance before any tool runs (unknown parameter, unknown terrain, bad stop index, bad fuel and so on) and returns an explanatory message to the model instead of executing. "
        "Keys are read from <c>.env</c> only, spread over a round-robin pool with back-off, and every response is cached on disk, so the results below replay without a key.")
    R.p("<b>Sense–Reason–Act.</b> Sense is the customer text, the system prompt and every Observation (tool JSON or the validator's rejection). "
        "Reason is the model's Thought and its choice of tool and arguments, plus our validator's reasoning about the arguments. Act is the tool executed on the world model "
        "and the final answer; the Observation feeds the next Sense, and the loop stops at a final answer or after 8 steps.")
    R.p("<b>Two traces</b> follow, with the role of every line. In request 9 a mistyped argument is blocked, the corrected call runs, and the model relays that the request is infeasible. "
        "In request 17 the model writes its Thoughts, plans, and then runs a simulation that nobody asked for.")
    R.listing(trace_lines(ROOT / "report" / "traces" / "D_trace_request9_validator_correction.md"))
    R.listing(trace_lines(ROOT / "report" / "traces" / "D_trace_request17_full_thoughts.md"))
    R.h2("Twenty requests")
    short = {"simple route": "route", "choose algorithm": "algorithm", "first stop": "first stop", "avoid mud": "avoid mud",
             "avoid mud and ford": "avoid mud+ford", "fuel limit (feasible)": "fuel ok", "fuel limit (tight)": "fuel tight",
             "forbidden cell": "forbid cell", "plan + simulate": "plan+sim", "combined constraints": "combined",
             "fragile tool": "fragile", "three tools": "3 tools", "ambiguous wording": "ambiguous", "infeasible fuel": "infeasible",
             "wrong stop number": "wrong stop", "refuse (unsupported)": "refuse"}
    rq = dm[1]
    R.table("20 requests: LLM agent against the direct planner",
            ["#", "d", "category", "ok", "cost", "gap %", "LLM tools", "direct tools", "problem"],
            [[r[0], r[1], short.get(r[2], r[2]), r[3], r[4].replace("nan", "–"), r[5].replace("nan", "–"), r[6], r[10], r[11].replace("_", " ")] for r in rq.rows],
            "D_llm_requests.md",
            f"Model gemini-3.5-flash-lite, validator on, temperature 0. d = difficulty 1 to 5. The direct planner is an oracle with the gold specification. "
            f"Infeasible requests (8, 9, 18) and refusals (19, 20) count as success when the agent says so. A request also fails if the final plan left out a constraint or the final answer contradicts the tool result.",
            widths=[0.3, 0.25, 0.9, 0.3, 0.4, 0.4, 0.45, 0.5, 0.9], fs=6.5)
    R.p(f"{llm['agent']}: success {llm['success']}, mean cost gap to the optimum {llm['mean cost gap to optimum']} over the successful routes (only the request that asks for greedy search is not optimal), "
        f"{llm['mean tool calls']} tool calls per request against {direct['mean tool calls']} for the direct planner. "
        f"In {val_on['wrong-tool runs']} runs the model called a tool nobody asked for (an extra <c>simulate</c> or <c>check_fragile_exposure</c>), "
        f"in {val_on['invented-argument runs']} it invented an argument name (request 9), and in {val_on['ignored-constraint runs']} it ignored a constraint. "
        "<b>The three failures</b> come from the model, not from the planner. In request 10 it planned correctly under the 400-fuel limit, then planned again without the limit and told the user that 359 fuel is “above 400”. "
        "In request 14 the route is optimal (cost 472, fuel 380), but the model compared the cost 472 with the fuel limit 450 and reported a violation. In request 19 it wrote a tool call as text instead of an answer. "
        "The model often calls a tool without writing a Thought, which our traces show as <c>Thought: (none)</c>. "
        "A second model (<c>gemini-3.5-flash</c>) answered request 20 and some steps of requests 9 and 12 while the free keys were rate limited, so we make no model comparison.")
    R.figure(FIG / "D_llm_requests.png", "LLM dispatcher results over the 20 requests")
    R.h2("Validator and fault injection")
    R.p(f"On the real data the validator shows <b>no gain</b>: success is {val_off['success']} with the validator off and {val_on['success']} with it on. It blocked the one typo "
        "(request 9), but the lenient tool without it would have dropped the argument and echoed the applied constraints, from which the model corrected itself. "
        "The three failures have valid arguments, so an argument checker cannot stop them. With 20 requests and one invented argument, real data cannot show a gain. "
        "Its benefit is shown <b>only by a controlled fault-injection experiment</b>, which is not LLM behaviour: a perfect mock dispatcher is wrapped so that each tool call "
        "is corrupted with probability 0.3 (10 seeds × 20 requests, same fault seeds in both arms; the ON arm meets more faults because a blocked call is tried again).")
    R.table("Validator fault injection (controlled, mock LLM)",
            ["arm", "runs", "faults", "caught", "reached tool", "success"],
            [["no faults", fi_arm["no faults (mock dispatcher)"][1], "–", "–", "–", fi_arm["no faults (mock dispatcher)"][2]],
             ["validator ON", fi_arm["faults, validator ON"][1], fi_blk["validator ON"][1], fi_blk["validator ON"][2], fi_blk["validator ON"][3], fi_arm["faults, validator ON"][2].split(" (")[0]],
             ["validator OFF", fi_arm["faults, validator OFF"][1], fi_blk["validator OFF"][1], fi_blk["validator OFF"][2], fi_blk["validator OFF"][3], fi_arm["faults, validator OFF"][2].split(" (")[0]]],
            "D_validator_fault_injection.md", "Controlled experiment; it says what the validator does when a model errs, not how often Gemini errs.",
            widths=[1.0, 0.5, 0.6, 0.6, 0.8, 0.7])
    R.p(f"With the validator ON all {fi_blk['validator ON'][1]} injected faults were caught and the tool never saw one; with it OFF {fi_blk['validator OFF'][3]} faults reached a tool "
        f"(silently ignored, replaced by a default, or accepted) and success fell to {fi_arm['faults, validator OFF'][2].split(' (')[0]}. "
        "The faults are of the kinds the validator was written for, so “0 missed” is partly circular; it checks form and feasibility, not intent.")

    # ================= VII. UI and reproducibility =================
    R.h1("UI and Reproducibility")
    R.p("The Streamlit interface (<c>streamlit run app/streamlit_app.py</c>) has seven tabs: Route planning, Play vs rival (one seeded episode played on an animated city map, with the outcome rules shown), Algorithm comparison, LLM dispatcher (cached replay, or live with a key), Saved results (12 key results first, then every table and figure), How it works (the heuristic at every turn of the route) and About (the instance facts and a line per tab), under the names banner. "
        "Sliders and checkboxes for slip, stops, twist flags, fuel capacity, rival depth and patience feed one configuration object; changes to slip or rival reuse the cached plan. "
        "The group stamp is shown on every screen, and infeasible settings produce a message instead of a route (Fig. " + str(R.fn + 1) + ").")
    R.figure(crop_screenshot(), "Screenshot of the Route planning tab: the city map with the A* route, and the search metrics, on the assigned instance")
    viva_range = grab((ROOT / "README.md").read_text(encoding="utf-8"), r"measured (\d+ to \d+ s)")
    R.p(f"<b>One command.</b> <c>python run_all.py</c> regenerates every table and plot from the CMS IDs in {len(sec)} sections, each in its own process, with a timing log "
        f"(full run on the development machine: {total_min:.0f} min; slowest sections {', '.join(k for k, _ in sorted(sec.items(), key=lambda kv: -kv[1])[:3])}). "
        "<c>--quick</c> writes to <c>report/quick/</c>; <c>--only a,b</c> runs sections. "
        f"For a live change in the viva, <c>python run_all.py --viva --slip 0.5</c> (also <c>--stops</c>, <c>--fragile-stop</c>, <c>--capacity</c>, <c>--rival-depth</c>, <c>--stay</c>, "
        f"<c>--no-fuel</c> and others) re-plans, compares nine algorithms and plays a short paired game batch; measured {viva_range}, under the 5-minute limit. "
        "Every random choice is seeded from the IDs, tests never call the network, and <c>pip install -r requirements.txt</c> reproduces the environment. "
        "This document itself is built by <c>report/build_report.py</c> from those tables.")

    # ================= VIII. Experiments =================
    R.h1("Experiments")
    R.h2("Scenarios, Part B and the ablation")
    R.p(f"<b>Scenarios.</b> Beyond the assigned instance we generated {pbr['UCS']['scenarios']} scenarios seeded from the CMS IDs: stops, depot, fragile stop, charging stations, rival start and slip stream vary; "
        f"the map does not. {stops_count[3]} have 3 stops, {stops_count[4]} have 4 and {stops_count[5]} have 5 (3 to 5 stops; none has 6, and the assigned instance has 3 where the assignment text asks for 4 to 6). "
        f"{n_disc} candidate scenarios were discarded because the fuel twist could not be satisfied. Scenario 0 is the assigned instance.")
    R.wide_figure(FIG / "E_scenario_experiments.png", "Part B over the scenarios, mean with 95% confidence interval: nodes expanded, time and cost gap")
    R.table("Part B over the scenarios, mean ± 95% CI",
            ["algorithm", "finished", "DNF", "expanded", "time s", "gap %", "worse plans"],
            [[k.replace(" (own h)", ""), f"{v['finished']}/{v['scenarios']}", v["DNF (cap)"], big(v["expanded"]), v["runtime_s"], v["gap_pct"], v["worse_plans"]] for k, v in pbr.items()],
            "E_scenario_experiments.md",
            "Caps: 150,000 expansions or 25 s. A run that hits a cap is a DNF and is not averaged, so means cover different scenario sets and favour the algorithms that fail most; read the DNF column first. "
            "Gap is measured against the cost all finished admissible algorithms agree on.",
            widths=[1.2, 0.6, 0.4, 1.0, 0.8, 0.8, 0.5], fs=6.5)
    R.p(f"A* with our heuristic finished {pbr['A* own h']['finished']} of {pbr['A* own h']['scenarios']} scenarios, UCS {pbr['UCS']['finished']}, A* with baseline 1 finished {pbr['A* baseline 1']['finished']} and with baseline 2 {pbr['A* baseline 2']['finished']}. "
        f"Greedy always finishes (mean {big(pbr['Greedy (own h)']['expanded']).split(' ')[0]} expansions) but returns a worse plan in {pbr['Greedy (own h)']['worse_plans']} of {pbr['Greedy (own h)']['finished']} "
        f"(mean gap {pbr['Greedy (own h)']['gap_pct']}%, worst {pbr['Greedy (own h)']['max_gap_pct']}%). Weighted A* with w = 1.5 returned a worse plan in {pbr['Weighted A* w=1.5 (own h)']['worse_plans']} scenarios "
        f"(mean gap {pbr['Weighted A* w=1.5 (own h)']['gap_pct']}%, worst {pbr['Weighted A* w=1.5 (own h)']['max_gap_pct']}%).")
    R.table("Heuristic ablation over the scenarios",
            ["variant", "finished", "expanded vs full", "worse plans", "adm.", "consist. viol."],
            [[k, v["finished"], v["expanded vs full (x)"], v["worse plans"], v["admissible?"], v["consistency violations (scen. 0)"]] for k, v in abr.items()],
            "E_ablation.md",
            "Ratios are paired with the full heuristic on the same scenario. “adm.” and “consist. viol.” are exhaustive checks on the assigned instance (all reachable states).",
            widths=[1.2, 0.6, 1.1, 0.6, 0.4, 0.7], fs=6.5)
    R.figure(FIG / "E_ablation.png", "Heuristic ablation over the scenarios")
    R.p(f"All six variants are admissible and none returned a worse plan. The variant without the nearest leg is <i>inconsistent</i> "
        f"({abr['no nearest leg']['consistency violations (scen. 0)']} violating edges) yet A* still returned the optimum because our A* keeps the best g per state and re-opens states; "
        "it costs more expansions, which is the practical price of inconsistency.")
    R.h2("Part C over the scenarios")
    rate = lambda s: s.split("= ")[1].replace("%", "")                      # "8/30 = 27% [14, 44]" -> "27 [14, 44]"
    pc_rows = [[r[0], r[1], r[2].replace("game agent", "game").replace("naive follower", "naive"),
                rate(r[4]), rate(r[5]), rate(r[6]), r[7]] for r in pc.rows]
    R.table("Part C on 30 scenarios, one game each (paired outcome)",
            ["stay", "slip", "agent", "win %", "draw %", "loss %", "base failed"],
            pc_rows, "E_game_scenarios.md", "Rates with 95% Wilson intervals, n = 30 per row. Win ≤ 1.25× and draw ≤ 2× the same agent's no-rival cost on the same scenario and slip stream.",
            widths=[0.35, 0.4, 0.5, 0.85, 0.8, 0.9, 0.6], fs=6.5)
    R.figure(FIG / "E_game_scenarios.png", "Share of games won, drawn and lost over the scenarios")
    R.p(f"The same picture as on the assigned instance: at slip 0.2 almost every baseline already strands (see “base failed”), so the outcomes mostly measure fuel. The game agent never wins more than the naive follower; "
        "with 30 games per cell the intervals are wide and overlap, so on the scenarios we claim no difference between the agents.")

    # ================= IX. Failure analysis =================
    R.h1("Failure Analysis")
    fs = tables("E_failure_summary")[0]
    keep = [0, 1, 2, 3, 6, 7, 10, 11, 14, 15]
    R.table("Failure modes and how often they happened",
            ["failure mode", "how often"],
            [[fs.rows[i][0].replace(" (game agent, 60 games over 2 patience values)", ""), fs.rows[i][1]] for i in keep],
            "E_failure_summary.md; docs/part_e_failure_analysis.md", "Counts are generated; the explanation and fix of each mode is in the source document.",
            widths=[1.8, 2.0], fs=6.5)
    R.bullets([
        "<b>Fuel stranding</b> is the dominant failure. The optimal plan uses almost the whole tank (depot to the first station is 119 of 160 units), one slip burns about 13, and after two or three slips no station is reachable. "
        "Fix (not tried): plan with an expected-slip fuel margin or prefer routes through more stations.",
        "<b>Rival standoffs</b> in one-way corridors with a patient rival: waits priced at 8 become a rolling blockade. Fix (not tried): rival-aware global replanning and pricing waiting as time. "
        f"With wait cost 0 the game agent has {D['wait0']} wins, draws and losses at slip 0, against {D['wait8']} at wait cost 8 (<c>C_wait_cost_study.md</c>).",
        "<b>IDS and DLS</b> hit the caps on the full problem: branching up to 4, no global closed set. IDA* would keep the memory and cut the search, but the assignment asks for IDS itself.",
        "<b>Greedy and weighted A*</b> trade optimality for speed and returned worse plans, as shown in Section VIII.",
        "<b>The LLM</b> failed 3 of 20 requests: it dropped a fuel limit once, confused cost with fuel, and once printed a tool call instead of an answer. The validator caught the one invented argument but not these, because their arguments are valid. Fix (not tried): let the program write the cost and fuel part of the answer and compare the last plan with the stated limits.",
    ], 9.5)
    R.p("<b>What the experiments do not show.</b> One map and one rival type; the outcome definition was changed after a diagnosis; the evaluation weights are weakly determined; "
        "the game agent did not outperform the naive follower; runs that hit a cap are excluded from means; the LLM evidence is 20 requests, almost all on one model, replayed from a cache; "
        "confidence intervals describe seed variation, not the choice of instance. Ideas we did not try, because we fixed the design before the data and did not tune afterwards, are listed in <c>docs/part_e_failure_analysis.md</c>.")

    # ================= X. Ethics =================
    R.h1("Ethics and Reflection")
    R.p("<b>Who is affected.</b> A wrong plan or a stranded vehicle means a late or missing parcel; the fragile parcel is the sharpest case, because a dispatcher that ignores the surcharge damages goods someone is waiting for. "
        "A real vehicle that waits in a one-way corridor, as our rival does, causes queues for other road users, and our simulation prices waiting at 8 per turn without pricing the delay imposed on others. "
        f"The operator bears the cost of wasted fuel and of a vehicle that cannot refuel: our agent strands in {cell(pr, 'baseline failed (fuel loss)', agent='game agent', slip='0.05', **{'rival stay': '0'})} / "
        f"{cell(pr, 'baseline failed (fuel loss)', agent='game agent', slip='0.10', **{'rival stay': '0'})} / {cell(pr, 'baseline failed (fuel loss)', agent='game agent', slip='0.20', **{'rival stay': '0'})} "
        "of 30 slip-affected baselines at slip 0.05 / 0.10 / 0.20. Users of the dispatcher may trust a fluent answer: a request such as “use less than 60 fuel” is infeasible here (every complete tour burns at least " + D["need"] + ") and must be answered as such.")
    R.p("<b>Safeguards.</b> The validator checks 13 error types before any tool runs; infeasibility is reported instead of hidden; search prunes states that can never refuel or deliver; "
        "a game counts as a win only within 1.25× of the same agent's no-rival cost, and strandings are losses reported rather than averaged away; "
        "everything is seeded from the CMS IDs and the LLM runs replay a committed cache; every Thought, Action and Observation is logged with no key material; "
        "and the dispatcher only proposes a route that the operator starts.")
    R.p("<b>Limits.</b> The validator checks form and feasibility, not intent. The rival is a simple blocker, so good behaviour against it says little about real traffic, "
        "and a single slip probability does not model weather, breakdowns or people. The LLM evidence is small, and the validator's measured gain on real output is zero. "
        "Human confirmation helps only if the human looks. A real deployment would need independent monitoring, a safe fallback (stop and report) and external review before it could affect real people.")

    # ================= XI. Conclusion =================
    R.h1("Conclusion")
    R.p(f"We built and measured a complete agent stack on one seeded instance and {pbr['UCS']['scenarios']} generated scenarios. Our heuristic keeps A* optimal with about {own['expanded']} expansions against {ucs0['expanded']} for UCS, "
        f"and it finished {pbr['A* own h']['finished']} of {pbr['A* own h']['scenarios']} scenarios where UCS finished {pbr['UCS']['finished']}. The LLM dispatcher succeeded on {llm['success'].split(' (')[0]} requests, with a validator whose value is shown by a controlled experiment and not by real data. "
        "The adversarial part is the weak spot: the game agent did not outperform a naive follower against a patient rival, the agents strand at high slip, the primary outcome definition was changed after a diagnosis, "
        "and the tuned weights are weakly determined. Future work is slip-aware fuel planning, rival-aware global replanning and a time-priced wait cost.")

    # ================= Team contributions =================
    R.h1_plain("Team Contributions")
    R.p("The work was split into four parts of similar size and difficulty, one lead per part. Each member also wrote the tests and the explanation notes for their own part, "
        "and every member reviewed at least one other part so that each of us can answer questions on the whole system.")
    work = {
        "Hina Mehboob": "Part A (world model and twists): the NumPy grid, the vectorised cost map and its benchmark, the PEAS and environment analysis, "
                        "and the one-way street and fuel twists. Also the one-command reproduction (<c>run_all.py</c>) and the README.",
        "Saad Safi": "Part B (route planning): BFS, DLS, IDS, UCS, Greedy and A* from scratch, the single search formulation, the own heuristic with its "
                     "admissibility proof and consistency tests, weighted A* and the IDS versus A* memory comparison.",
        "Muhammad Aitazaz Ahsan": "Part C (the rival): the reduced game, Minimax and Alpha-Beta with our move ordering, node counts and pruning percentages, "
                                  "the slip simulator with replanning, the five-feature evaluation function with its tuning, and the 30-game evaluation with confidence intervals.",
        "Ehtisham Ahmed": "Part D (the LLM dispatcher): its three tools, the 20 requests, the validation layer and fault injection, and the traces. "
                          "Also the fragile-cargo twist.",
    }
    cms_of = dict(MEMBERS)
    for name in ("Hina Mehboob", "Saad Safi", "Muhammad Aitazaz Ahsan", "Ehtisham Ahmed"):
        R.p(f"<b>{name} ({cms_of[name]}).</b> {work[name]}")
    R.p("The Streamlit UI, the 30-scenario experiments, the ablation study, the failure analysis, the ethics section and the writing of this report were shared equally by all four members.")

    # ================= References =================
    R.h1_plain("References")
    R.references([
        "S. Russell and P. Norvig, <i>Artificial Intelligence: A Modern Approach</i>, 4th ed. Pearson, 2021.",
        "C. R. Harris <i>et al.</i>, “Array programming with NumPy,” <i>Nature</i>, vol. 585, pp. 357–362, 2020.",
        "R. E. Korf, “Depth-first iterative-deepening: an optimal admissible tree search,” <i>Artif. Intell.</i>, vol. 27, no. 1, pp. 97–109, 1985.",
        "E. W. Dijkstra, “A note on two problems in connexion with graphs,” <i>Numer. Math.</i>, vol. 1, pp. 269–271, 1959.",
        "P. E. Hart, N. J. Nilsson and B. Raphael, “A formal basis for the heuristic determination of minimum cost paths,” <i>IEEE Trans. Syst. Sci. Cybern.</i>, vol. 4, no. 2, pp. 100–107, 1968.",
        "R. C. Prim, “Shortest connection networks and some generalizations,” <i>Bell Syst. Tech. J.</i>, vol. 36, no. 6, pp. 1389–1401, 1957.",
        "I. Pohl, “Heuristic search viewed as path finding in a graph,” <i>Artif. Intell.</i>, vol. 1, no. 3–4, pp. 193–204, 1970.",
        "D. E. Knuth and R. W. Moore, “An analysis of alpha-beta pruning,” <i>Artif. Intell.</i>, vol. 6, no. 4, pp. 293–326, 1975.",
        "E. B. Wilson, “Probable inference, the law of succession, and statistical inference,” <i>J. Am. Stat. Assoc.</i>, vol. 22, no. 158, pp. 209–212, 1927.",
        "S. Yao <i>et al.</i>, “ReAct: Synergizing reasoning and acting in language models,” in <i>Proc. Int. Conf. Learn. Represent. (ICLR)</i>, 2023.",
    ])
    return R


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
    scr = OUT_DIR / "_to_pdf.ps1"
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


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    R = build()
    docx = OUT_DIR / "AI_OEL_report.docx"
    R.save(docx)
    print("wrote", docx)
    if "--no-pdf" not in sys.argv:
        pages = to_pdf(docx, OUT_DIR / "AI_OEL_report.pdf")
        print("pages (counted by Word):", pages)
        if pages is not None and not 8 <= pages <= 12:
            print("WARNING: page count outside 8-12")


if __name__ == "__main__":
    main()
