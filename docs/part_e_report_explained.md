# Part E: the IEEE report

Group: Saad Safi (466810) | Muhammad Aitazaz Ahsan (457366) | Ehtisham Ahmed (486682) | Hina Mehboob (465967)

## What was built
* `report/build_report.py`: builds `report/report/AI_OEL_report.docx` (two columns, 10 pt Times, US Letter, IEEE margins) with python-docx and converts it to `AI_OEL_report.pdf` through Word (COM) because no LaTeX is installed. Run `python report/build_report.py` (`--no-pdf` for docx only).
* `report/mdtables.py`: reads the markdown tables in `report/tables/` (`tables(name)[i]`, `cell(...)`, `num(...)`, `grab(...)`). The tables and the measured numbers in the text come from here, from `src/config.py`, or from `report/run_log.txt`. A few fixed facts inside sentences (for example "about 13 fuel per slip", or the three LLM failures) are typed and were checked against the tables by hand.
* Footer on every page = the group stamp + page number. Every table note ends with the stamp; figure captions carry it too (the stamp inside the image is small). `wide_figure()` puts a three-panel figure across both columns so its labels stay readable; `trace_lines()` shortens a saved trace and labels every line SENSE, REASON or ACT.
* `report/screenshots/ui_plan.png`: real screenshot of the running Streamlit app (headless Chrome, `--virtual-time-budget`), cropped by the builder.
* `tests/test_report.py`: builds the report and checks stamp, table/figure counts and the Team Contributions section.

## Honest points the report states
Part C outcome-definition change; validator gain only from the controlled fault injection; game agent does not beat the naive follower; strandings at high slip; 3 stops vs the PDF's 4-6; tuned weights weakly determined; Team Contributions must be confirmed by the group.

## Likely viva questions
1. *Why is the report built by a script?* So a table change regenerates every number; no hand-typed figures.
2. *Why python-docx and Word?* No LaTeX on the machine; Word exports the PDF and gives the page count.
3. *Why was the outcome definition changed?* Absolute budgets measured the slip (Section V-E); paired budgets isolate the rival's effect. It was changed after seeing data, and the report says so.
4. *Does the validator help?* Not on the real 20 requests (17/20 with and without); only the controlled fault injection shows a gain.
5. *Does game search help?* Not against the patient rival: the naive follower is as good or better.
