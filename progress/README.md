# progress/: where the project is recorded

Read in this order:

| File | What it holds | Updated |
|---|---|---|
| [PLAN.md](PLAN.md) | The development plan we follow: stages 0-10, the steps of each, and when each counts as done, plus target layout and risks | when the plan changes |
| [REQUIREMENTS_TRACKER.md](REQUIREMENTS_TRACKER.md) | Every requirement of the project PDF → stage → status (pending / in progress / done + evidence) | end of every stage |
| [DECISIONS.md](DECISIONS.md) | Every design choice the PDF leaves open (slot length, capacity, twist rule, BN structure, ...), with reason and status | when a decision is taken or changed |
| [PROGRESS_LOG.md](PROGRESS_LOG.md) | Dated log: what was done, what is next | every session |
| [01_project_analysis.md](01_project_analysis.md) | First analysis: the instructor files, our instance, OEL-vs-project gap analysis | one-off (2026-12-22) |
| [project_instance.json](project_instance.json) | Output of `python oel_instance.py --project 466810 457366 486682 465967` | one-off |

## Where things are
```
OEL and Project/
  instructor_docs/      original instructor files (untouched copies)
  oel/                  clean clone of the finished OEL (branch main), reference only
  project/              THE WORKING REPO (git branch `project`)
    progress/           this folder
    docs/specs/         spec PDFs + both generators (copied from instructor_docs)
    ...                 OEL code, extended stage by stage (see PLAN.md, "Target folder layout")
```

## Current status
All stages of PLAN.md and the new animated dashboard are done (2026-12-23). Open for the group: team contributions in the report, rehearsal. See the top entry of PROGRESS_LOG.md.
