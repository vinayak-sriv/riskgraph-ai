# Evaluation hardening — 2026-11-27

## Scope

This working-copy evaluation adds decision metrics and a real source-to-verdict
path for the 100 provisional synthetic records. It is not a real-world vulnerability
benchmark or independent human release sign-off. Corpus JSONL, source fragments,
manifest, scoring oracle, policy weights, and thresholds are unchanged.

The IR-only suite measures graph/policy agreement using its expected canonical IR.
Source mode measures what Spoon actually emits and the preliminary decision the
platform reaches from that evidence. No target application is built or executed;
no authorization probe is sent. AI enrichment was disabled for the live evaluation.

## Results

| Observation | IR-only | Source-to-verdict |
|---|---:|---:|
| Completed records | 100/100 | 100/100 |
| Wrong BLOCK on provisional benign cases | 0/50 | 0/50 |
| REVIEW on provisional benign cases | 2/50 (4%) | 22/50 (44%) |
| Positive structural cases receiving BLOCK | 20/30 | 20/30 |
| Positive structural cases receiving REVIEW or BLOCK | 30/30 | 30/30 |
| Ambiguous/malformed cases receiving ALLOW | 0/20 | 0/20 |

These labels describe authored structural scenarios, not confirmed vulnerabilities.
The source comparisons against the preserved v1 expectations are:

| Measure | Agreement |
|---|---:|
| Endpoint routes | 100/140 (71.43%) |
| Authorization, counting missing routes as disagreements | 100/140 (71.43%) |
| Resource sensitivity, including missing resources | 90/140 (64.29%) |
| Exact canonical IR per before/after revision | 150/200 (75%) |

Counts are micro-aggregated across before/after revisions. Empty expected/actual
sets do not contribute to endpoint/auth/sensitivity denominators. These comparisons
measure fixture agreement, not external extraction accuracy.

## Error and burden analysis

1. **Forty missing expected route observations are surface/fixture mismatches.**
   Ten cosmetic cases change only a trailing comment outside handlers; ten
   ambiguous cases have identical source before/after. Their expected IR contains
   a route in both revisions, but changed-surface extraction emits none. This does
   not establish a failure to discover those routes in a full application scan.
   The unchanged ambiguous cases do not exercise complex-auth extraction here.
2. **Ten further sensitivity disagreements are a documented fallback mismatch.**
   Exposure fixtures expect Catalog LOW. The actual unmatched repository-backed
   fallback is MEDIUM. Both values are preserved rather than adjusting the oracle.
3. **Twenty additional benign REVIEWs come from empty extracted surfaces.** Ten
   cosmetic and ten empty changes hit the existing platform quality floor. Two
   protected CRITICAL additions retain the rubric's delta-based REVIEW.
4. **Coverage and confidence are separate.** Mean observed coverage is 1.0 while
   60 results have HIGH and 40 have LOW confidence. The analyzer's empty-surface
   coverage convention does not mean extraction is complete.
5. **Non-GET exposure remains a rubric limitation.** Five POST new-public cases
   and five POST resource-exposure cases receive REVIEW rather than BLOCK.

Coverage and the rubric were not changed to improve these numbers. Startup attempts
that could not initialize temporary services produced no completed extraction
report. The first complete run and the final provenance-bearing rerun are retained
separately. This synthetic suite is development material, not the untouched human pilot.

## Changes and compatibility

- `tools/evaluation/decision_metrics.py` consumes explicit labels and observed
  outcomes. It publishes denominators and separate BLOCK/REVIEW-or-BLOCK confusion
  matrices. Ambiguous/malformed, unlabeled, failed, and unsupported cases stay
  visible; absent denominators are null.
- `corpus.py evaluate --extract` creates verified two-commit repositories and calls
  local `/analyses`, recording real source evidence, quality, diagnostics, commits,
  analyzer configuration, and scores. No expected IR or quality replaces extraction.
- Existing top-level binary corpus metrics remain graph-path metrics. New decision
  metrics are additive. Failed/unsupported runs exit unsuccessfully after reporting.
- Scoring implementation `1.1.0` compares the highest coherent state of each supplied
  revision for summaries. Finding decisions and reason codes use paired affected
  route/resource scores. Unrelated exposure cannot promote another finding to BLOCK.
- `risk_result.scoring_version` and scan identity revision 2 distinguish the corrected
  implementation from history while keeping policy `1.0.0`. Historical results with
  no scoring version remain unversioned when parsed.
- Result schemas, dashboard types, AGENTS.md, and the technical decision policy are
  updated. Stage 3 endpoint IR is unchanged. Existing historical evidence is retained.

An existing public CRITICAL GET plus a new public MEDIUM POST now has summary
**65 → 65, delta 0**, and finding **0 → 52, delta +52**, yielding REVIEW. The
summary is a maximum, not an additive total, so new findings can leave it unchanged.

## Reproduction

From the root with the documented Python dependencies:

```powershell
python datasets/risk-corpus/tools/corpus.py validate
python datasets/risk-corpus/tools/corpus.py evaluate --split all --output tmp/evaluation-2026-11-27/ir-current.json
```

For source mode, start the documented local Java analyzer, graph service, and
platform on their standard ports with the generated repository root allowlisted.
Set `RISKGRAPH_MAX_AI_FINDINGS=0` before starting the platform. Authentication uses
the existing ignored bootstrap password file; `RISKGRAPH_PASSWORD_FILE` selects a
separate local credential file if required.

```powershell
python datasets/risk-corpus/tools/corpus.py evaluate --extract --split all --output tmp/evaluation-2026-11-27/source-corpus.json
```

Use `--compose` for the documented `/analysis-repositories` mount, or `--fixture-root`
to select another generated directory. Modified/unregistered fixture directories
are preserved and rejected, never overwritten.

## Evidence identity and release limits

Reports include project HEAD, dirty-working-tree status, evaluator/input hashes,
dependency versions, and the corpus-manifest hash. Source cases include immutable
fixture commits, source locations, analyzer version/configuration, and actual quality.
HEAD alone does not identify this working copy, which includes pre-existing edits.
These results do not replace the December 4 freeze or December 5 clean-checkout gate.

The compact machine summary is `evaluation-2026-11-27-summary.json` alongside this
document. Full output remains in `tmp/evaluation-2026-11-27/`. Human pilot labels,
classifier training, independent sign-off, and the scheduled release rehearsal are
separate workstreams. No project commit or GitHub publication is part of this run.
