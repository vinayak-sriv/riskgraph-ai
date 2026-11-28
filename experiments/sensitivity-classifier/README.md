# Resource-sensitivity classifier (experimental)

Offline experiment only: nothing here is used by RiskGraph's verdicts, and no
shared contract or service depends on it.

Question: can learned classification of persisted resources agree better with
human labels than RiskGraph's existing sensitivity rules? Baseline details are
in `EVALUATION_PLAN.md`, which labellers do not read before labelling.

| File | Purpose |
| --- | --- |
| `LABELING_GUIDE.md` | Rubric labellers follow |
| `EVALUATION_PLAN.md` | Level mapping and baselines; evaluators only, never shown to labellers before labelling |
| `entity-record.schema.json` | One resource's metadata (names and types only, never values) |
| `label.schema.json` | One labeller's independent label |

Sheets, label collection and agreement: `tools/labeling/labeling.py`, which
only accepts a record manifest bound by hash to a selection manifest
(`tools/labeling/selection.schema.json`).
Training and evaluation scripts follow once the Dec 1 checkpoint is assessed.
