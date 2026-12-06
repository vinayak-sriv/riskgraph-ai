# How to fill in your labelling sheets

Two sheets each, for Sanidhya and Vinayak. Work alone, and do not look at
RiskGraph's results for these projects or discuss answers until both of you
have finished. Full rules: `datasets/pr-pilot/LABELING_GUIDE.md` and
`experiments/sensitivity-classifier/LABELING_GUIDE.md` (version 1.1).

Before starting, fill in your row in `LABELLER_EXPOSURE.md`. Do not open
`experiments/sensitivity-classifier/EVALUATION_PLAN.md` until you have finished.

## Sheet 1 — code changes (`datasets/pr-pilot/sheets/pr-pilot-<you>.csv`, 40 rows)

Open the `link` to see the change on GitHub. Ask: *after this change, can
someone who is not logged in see or change sensitive data they could not
before?*

| Column | Fill with |
| --- | --- |
| `label` | `POSITIVE`, `AUTHENTICATED_WEAKENING`, `NEGATIVE`, `OUT_OF_SCOPE` or `INSUFFICIENT_CONTEXT` |
| `notes` | One line on why; required for `OUT_OF_SCOPE` and `INSUFFICIENT_CONTEXT` |
| `saw_tool_output` | `NO` (or `YES` if you saw RiskGraph's answer; that row is then set aside) |
| `method_security_active` | `YES`, `NO`, `UNKNOWN` or `NOT_APPLICABLE` (only matters when an annotation changed) |
| `evidence_level` | Leave blank: these are real commits, not mutations |

Some old commits change many files at once. Judge only the access-control
effect; if it is too big to tell, `INSUFFICIENT_CONTEXT` is a valid answer.

## Sheet 2 — data types (`experiments/sensitivity-classifier/sheets/sensitivity-<you>.csv`, 73 rows)

Use only the class name, package and fields shown. Open the `link` only to
read the class, never real data.

| Column | Fill with |
| --- | --- |
| `label` | `SENSITIVE`, `ORDINARY` or `INSUFFICIENT_CONTEXT` |
| `notes` | Optional; say what is missing for `INSUFFICIENT_CONTEXT` |
| `saw_tool_output` | `NO` (or `YES`, as above) |

A few classes show no fields because they inherit them from a parent class;
judge from the name and the linked source, or use `INSUFFICIENT_CONTEXT`.

## When you are done

Save the CSV without renaming it or changing other columns, and say so in the
work log. Labels are collected only after both of you have finished.
