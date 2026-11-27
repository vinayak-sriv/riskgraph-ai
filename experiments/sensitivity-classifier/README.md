# Resource-sensitivity classifier (experimental)

Offline experiment only: nothing here is used by RiskGraph's verdicts, and no
shared contract or service depends on it.

Question: can learned classification of persisted resources agree better with
human labels than the existing sensitivity rules and their MEDIUM fallback?

| File | Purpose |
| --- | --- |
| `LABELING_GUIDE.md` | Rubric labellers follow, including the five-level to binary mapping |
| `entity-record.schema.json` | One resource's metadata (names and types only, never values) |
| `label.schema.json` | One labeller's independent label |

Sheets, label collection and agreement: `tools/labeling/labeling.py`, which
only accepts a record manifest bound by hash to a selection manifest
(`tools/labeling/selection.schema.json`).
Training and evaluation scripts follow once the Dec 1 checkpoint is assessed.
