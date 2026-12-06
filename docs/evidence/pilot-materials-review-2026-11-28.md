# Frozen pilot review and development evaluator handoff

Reviewed on 2026-11-28. Materials commit: `7829283e22dca7a3be603ce16244cb85c7ab6d13`, branch `claude/data-classifier`, worktree `worktrees/claude-data-classifier`.

This is a separate AI-assisted code/source review and local test run. Human labels and independent human release sign-off are not supplied by this review. No RiskGraph predictions, model training, target builds, target application execution, security probes, or GitHub publication occurred.

## Manifest identity log

These SHA-256 values match the handoff and were independently recomputed:

| Manifest | SHA-256 |
| --- | --- |
| PR pilot records | `cb435e8ab12a5480eb78b53ebbd868cfc0e9fb1890852957f088aa47037747dd` |
| PR pilot selection | `c8772b174dcf5197526d5beb35a5c42216ab193d345f46f7202eadee23fc941c` |
| Sensitivity records | `d9e4df7f5d1e9993c45b50acbba16c607c6f440ff04fcffd950b841b564927a7` |
| Sensitivity selection | `a4f08323429858b21ba5b2786dc98c1f7cd98751dd7f36a1fe537b3c1800bb10` |

## Integrity checks

- Both manifests pass the existing schema/hash/identity/group validation.
- Re-running the unmodified sampler on Windows with seed 20261128 reproduced all four files byte-for-byte. Reproduction artifacts are in `tmp/reviews/7829283-reproduction/`.
- Every one of the 40 selected heads is a commit and ancestor of its registered repository pin. Its recorded base is its actual first parent, and its changed-file list matches Git.
- All 73 entity source paths and class identities resolve at their recorded commits. Every displayed field name appears in its source blob. This checks source correspondence, not full field-extraction completeness or semantic sensitivity.
- No duplicate natural identities or cross-family exact class-name/field-list duplicates were found.
- All four sheets contain exactly their manifest's records, blank answer/attestation fields, the intended reviewer identity, and pinned links. The two reviewer orders differ. No model verdicts or mutation operator fields appear in these sheets.
- Group assignment matches the recorded seed. PR counts: 21 development, 19 final. Entity counts: 54 development, 19 final. Both experiments use the same family assignments.
- Development groups: eladmin, boot-admin, spring-boot-jwt, piggymetrics. Final groups: Petclinic, JHipster, BankingPortal.

## Reviewer packet correction before labeling

The CSVs are blank, but the full sensitivity guide linked by `datasets/pr-pilot/sheets/HOW_TO_LABEL.md:5-6` tells reviewers that the existing rules classify every repository-backed record SENSITIVE (`experiments/sensitivity-classifier/LABELING_GUIDE.md:49-52`). This reveals the baseline's answers. Move that evaluation/baseline explanation out of the human reviewer packet. Retain the agreed human sensitivity rubric and neutral attestation instructions. This does not require changing sample identities, resampling, or retuning the split.

Record any prior baseline/policy or eligibility exposure, especially for Vinayak, rather than describing reviewers as unaware of the baseline. Prior eligibility discussions are not actual saved scan results, so they are not automatically equivalent to `saw_tool_output=YES`; record the nature of exposure honestly, follow the confirmed protocol for eligibility, and disclose the limitation. If a reviewer has seen an actual answer for a record, they must attest YES for that record. Do not automatically fill NO.

Review the actual historical base/head revisions for each PR record. The current pinned repository's security configuration is not evidence of what protected an older selected revision. Do not infer NEGATIVE from the shortlist's current-version eligibility conclusions.

The draft human-labeling decisions still need team confirmation before labeling. The data freeze fixes selected identities; it does not by itself constitute confirmation of the rubric or independence of the labels.

## Limitations retained

- Entity metadata uses pattern extraction and omits inherited fields. Empty-field records and other inherited data must be handled consistently with the confirmed rubric. These are source records, not 73 reviewed labels or a guaranteed viable training set.
- With only 19 held-out entities and three final repository groups, the classifier remains exploratory. Do not change the split to improve results after observing labels or predictions.
- The original Petclinic family has been used in existing development/evaluation material. The pilot's internal family separation is intact, but it does not establish that the broader Petclinic family was unseen throughout project development. Disclose that distinction in any cross-repository generalization claim.
- Large historical changes may remain INSUFFICIENT_CONTEXT. Preserve them and their exclusion counts rather than replacing them after observing outcomes.
- These are stratified, repository-quota samples. Report per-stratum/per-repository denominators; the pooled rate does not automatically estimate all GitHub changes.

## Codex implementation

Added `tools/evaluation/pr_pilot.py` and `tests/tools/test_pr_pilot.py` in the main checkout, without editing Claude's worktree or production policy.

The adapter locks the accepted PR manifest hashes, verifies local clone/source identities, and prepares only development requests. It validates saved labels against the pilot schema, requires the two specified reviewers, preserves disagreements, accepts explicit adjudications matching the original votes, and honors the labeling tool's quarantine sidecar. No request can run until the development reviews are complete and disagreements resolved. Exposed cases stay visible and are never scanned.

Only agreed/adjudicated NEGATIVE and POSITIVE cases enter binary decision metrics. AUTHENTICATED_WEAKENING, OUT_OF_SCOPE, and INSUFFICIENT_CONTEXT have separate outcome counts. Failed/unsupported analyses stay visible. No positive support means recall and F1 are unavailable. Results use the static pre-validation verdict and do not imply runtime confirmation. No extraction-accuracy claim is invented without human endpoint-level references.

An offline plan was generated successfully: `tmp/reviews/7829283-development-plan.json`. It contains 21 development requests, 19 unscheduled final records, and 21 MISSING_REVIEW statuses. No `/analyses` calls were made. The current adapter intentionally offers no final-split execution option; final evaluation needs a separately reviewed post-freeze entry point.

Offline planning command from the main checkout:

```powershell
python -m tools.evaluation.pr_pilot --materials-root worktrees/claude-data-classifier --clones-root worktrees/claude-data-classifier/tmp/pilot-repos --out tmp/reviews/pilot-development-plan-next.json
```

When the blind reviews and any adjudications are saved, execution uses the same command with `--labels <collected-labels.jsonl>`, optionally `--resolutions <completed-disagreements.csv>`, and `--execute`. The local platform/analyzer must be configured to read the registered clone root; the adapter does not reconfigure services. Each output path must be new. Do not execute merely to test connectivity while labeling is unfinished. The adapter contacts only the existing localhost platform and never sends target-app authorization probes.

## Validation and requested cross-review

- Claude materials: **23 passed** for `tests/labeling` plus the text-generation regression on Windows; Ruff lint/format clean.
- Codex adapter, existing decision/source evaluator tests, and text-generation regression: **22 passed** with a fresh short workspace `--basetemp`. The default sandbox temporary directory caused two existing source-fixture setup tests to exceed native Windows Git path limits; rerunning in a fresh short directory passed. No global long-path setting was changed.
- Ruff lint/format for the new adapter and tests passed.
- The local fake-session tests exercise final-request refusal, missing-review/disagreement refusal before calls, exposure exclusion, mechanism-specific denominators, unsupported/failed outcomes, source-provenance rejection, invalid verdicts, and adjudication integrity. They do not demonstrate a live platform run on this pilot.

Claude should review the adapter's label joins, exclusions, source identity, and report denominators. Sample identities need no revision from the integrity audit. Correct the reviewer-guide baseline hint before issuing or completing the packets, then proceed with human labeling and the December 1 classifier checkpoint. Keep final-split predictions withheld until after the December 4 code freeze.

All changes remain local and uncommitted. No push or publication is authorized by this report.
