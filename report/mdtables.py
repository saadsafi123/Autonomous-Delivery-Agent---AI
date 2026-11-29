"""Tiny reader for the markdown tables written by the experiment scripts.

The report never types a number by hand: build_report.py asks this module for a
cell of a generated table (report/tables/*.md) and puts it into the text.

    t = tables("B_heuristic_comparison")[1]        # second table of that file
    cell(t, "expanded", heuristic="own: nearest + MST + farthest")
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

TABLE_DIR = Path(__file__).resolve().parent / "tables"


@dataclass
class Table:
    title: str          # last non-table line before the table (often a bold caption)
    head: list          # column names
    rows: list          # list of lists of strings

    def col(self, name: str) -> int:
        if name not in self.head:
            raise KeyError(f"column {name!r} not in {self.head}")
        return self.head.index(name)

    def find(self, **where) -> list:
        """Rows whose cells equal the given strings (column names with spaces: use dict form via findd)."""
        return self.findd(where)

    def findd(self, where: dict) -> list:
        out = []
        for r in self.rows:
            if all(r[self.col(k)] == str(v) for k, v in where.items()):
                out.append(r)
        return out


_cache: dict = {}


def tables(name: str) -> list:
    if name in _cache:
        return _cache[name]
    text = (TABLE_DIR / f"{name}.md").read_text(encoding="utf-8")
    out, last, block = [], "", []

    def flush():
        nonlocal block
        if block:
            cells = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in block]
            cells = [c for c in cells if not all(re.fullmatch(r":?-{2,}:?", x) for x in c)]
            out.append(Table(last, cells[0], cells[1:]))
            block = []

    for ln in text.splitlines():
        if ln.startswith("|"):
            block.append(ln)
        else:
            flush()
            if ln.strip():
                last = ln.strip()
    flush()
    _cache[name] = out
    return out


def cell(t: Table, col: str, **where) -> str:
    rows = t.findd(where)
    if len(rows) != 1:
        raise LookupError(f"{len(rows)} rows match {where} in table {t.title!r}")
    return rows[0][t.col(col)]


def cellw(t: Table, col: str, where: dict) -> str:
    rows = t.findd(where)
    if len(rows) != 1:
        raise LookupError(f"{len(rows)} rows match {where} in table {t.title!r}")
    return rows[0][t.col(col)]


def num(s: str) -> float:
    """First number in a cell: '4,355' -> 4355, '+11.9' -> 11.9, '21 (70%) [52, 83]' -> 21."""
    m = re.search(r"[-+]?\d[\d,]*\.?\d*", s)
    if not m:
        raise ValueError(f"no number in {s!r}")
    return float(m.group(0).replace(",", ""))


def text(name: str) -> str:
    return (TABLE_DIR / f"{name}.md").read_text(encoding="utf-8")


def grab(txt: str, pattern: str, group: int = 1) -> str:
    m = re.search(pattern, txt)
    if not m:
        raise LookupError(f"pattern {pattern!r} not found")
    return m.group(group)


if __name__ == "__main__":      # python report/mdtables.py <name>  -> list the tables of a file
    import sys
    for i, t in enumerate(tables(sys.argv[1])):
        print(i, len(t.rows), "rows |", t.title[:70], "|", t.head[:6])
