# Pilot evaluator cross-review fixes

Date: 2026-11-28. Addresses Claude's review of the uncommitted development adapter. All changes remain local and uncommitted; no publication is authorized. The production scoring policy and Claude's worktree were not edited.

## Fixed findings

1. **Evaluation integrity aborts the run.** Returned commit/path mismatches, invalid result status/verdict/required fields, and structured platform provenance/contract errors raise `EvaluationIntegrityError`. They cannot enter FAILED counts, and no later case is requested. An aborted run does not write a completed metrics report. Only handled API/transport failures become failed/unsupported attempts; unexpected programming errors propagate.
2. **Repository roots are checked before analysis.** The adapter resolves every request path and checks it against existing native allowed roots. It uses `RISKGRAPH_ALLOWED_REPOSITORY_ROOTS` with the native path separator, otherwise the platform/local-launcher's `samples/generated` default. `--allowed-root` is an explicit repeatable override; it must reflect BOTH running services. It changes neither service configuration nor their allowlists. A blocked root check prevents execution, not merely one case.
3. **Degraded results are visible.** Valid COMPLETE/DEGRADED scans both have completed static decisions, but each case retains `scan_status`; the report also includes `degraded_count` and `scan_status_counts` alongside quality/diagnostics. DEGRADED does not necessarily mean the static extraction alone degraded: AI enrichment may also set that status.
4. **Adjudication cannot replace agreement.** A resolution requires both original votes, matching the adjudication row, and the votes must differ.
5. **Actual materials identity is recorded.** Reports retain the accepted sample-freeze commit separately and record the actual materials HEAD, tracked dirty state, and hashes of the applicable guides/schemas/exposure/evaluation documents. The current materials HEAD is `81d30707c3f0f7356089d74223504a0a84089519`; the frozen sample hashes remain unchanged.
6. **General exposure travels with results.** `LABELLER_EXPOSURE.md` is embedded as text with its relative path and SHA-256, independently of per-record output exposure. Its reviewed hash is `26afdcf263888f4f3cbb8f74e83619f98f878666f7fee8c89850ceb32b83e551`. Input files are hashed before execution and checked for changes before reporting.
7. **Unsupported status uses structured codes.** The shared local verification client now raises `PlatformRequestError` with the HTTP status and validated JSON `code`, including after its one 401 reauthentication retry. It remains a RuntimeError subclass for existing callers. The adapter checks the structured code `UNSUPPORTED_FRAMEWORK`; arbitrary exception text cannot select that category. It does not copy response bodies into reports. Authentication/access/configuration errors abort; structured integrity errors abort; other handled API/transport failures remain explicit attempts. Adapter/client hashes are both recorded and checked for changes.

The platform's `PipelineErrorHandler` returns UNSUPPORTED_FRAMEWORK as a JSON code with HTTP 422, directly from framework detection in `SourceScanService`. Mock HTTP tests exercise that real response shape through `PlatformSession.call`, including the authentication retry. This does not claim a live stack execution.

## Concrete repository registration

The original `worktrees/claude-data-classifier/tmp/pilot-repos` paths fail the default roots check for all 21 development requests. The corresponding offline artifact is `tmp/reviews/81d3070-root-preflight-original.json` (BLOCKED, no scan sent).

Only the four development repositories now have local object/metadata copies under:

```text
samples/generated/pr-pilot-repositories/hb0730_boot-admin
samples/generated/pr-pilot-repositories/murraco_spring-boot-jwt
samples/generated/pr-pilot-repositories/sqshq_piggymetrics
samples/generated/pr-pilot-repositories/elunez_eladmin
```

Their original public origin URLs and pinned HEADs were verified before and after copying. Only `.git` metadata/objects were copied; the destination working trees have zero Java files. No checkout, target script/build, network fetch, target application execution, or analysis occurred. Existing source clones were preserved. No final-split repository was staged. These generated copies are local ignored artifacts, not additional selected samples.

Native Git's clone subprocess encountered a Windows sandbox MSYS process-namespace error, so registration used a filesystem copy of the already complete local Git metadata instead. No escalation or global Git configuration change was needed. This fallback did not change source identities or execute repository code.

The registered paths pass the default native root check. The offline plan is `tmp/reviews/81d3070-development-plan-registered-v2.json`: 21 development cases, 19 unscheduled final records, and 21 MISSING_REVIEW statuses. No `/analyses` request was sent. Native platform/analyzer processes must both actually use the declared root; the CLI does not introspect or attest a running service's environment. Docker's container paths are not interchangeable with these native Windows paths.

Planning command, from the main checkout:

```powershell
python -m tools.evaluation.pr_pilot --materials-root worktrees/claude-data-classifier --clones-root samples/generated/pr-pilot-repositories --out tmp/reviews/pilot-next-plan.json
```

Each output path must be new. Execution additionally requires the saved blind labels and any completed disagreement resolutions, with `--execute`; do not execute while labeling is unfinished. The adapter intentionally does not execute the final split.

## Verification

- `pytest tests/tools tests/release/test_text_generation.py` with a fresh short workspace basetemp: **42 passed** on Windows / Python 3.12.10.
- Ruff lint and format checks passed for the changed adapter/client and tests.
- Tests cover immediate abort on provenance/contract violations, zero calls when any root is denied, separate degraded reporting, agreement-overriding adjudication refusal, actual materials/exposure snapshots, and structured error classification/auth retry. Existing source/decision/local-launcher/release/sandbox-build helper tests remain passing.
- The original and registered native root plans demonstrate BLOCKED versus PASSED without generating predictions.
- Source acquisition from an empty working tree was checked with an inert, two-commit Java fixture using the existing compiled `GitSourceAcquirer`. Both before/after snapshots and the changed-file count matched. Runner: `tmp/reviews/NoCheckoutAcquisitionCheck.java`. Compiled acquirer SHA-256: `25ae2e2be571fdce36614361a1f553b2ca0e382cc789870154ffc6e2c38028bf`. This uses the cached compiled analyzer class, not a fresh analyzer build; it is an acquisition check, not a real-pilot Spoon/graph/verdict run.

## Claude materials review

The guide change at 81d3070 resolves the reviewer baseline hint: the baseline explanation is now in evaluator-only `EVALUATION_PLAN.md`; the sensitivity guide is version 1.1 and HOW_TO_LABEL points to it. The exposure document records Vinayak's prior baseline/eligibility knowledge and asks both reviewers to complete their own declarations. These are appropriate corrections without resampling. No statement in this review substitutes for their declarations or for team confirmation of the draft rules.

## Remaining validation boundary

Live `/analyses` execution of this pilot remains intentionally untested until the human reviews are complete. No real pilot predictions or final-split results were produced. Labels must not be assigned or inferred from the API, this adapter, or these checks. This is AI-assisted implementation verification, not independent human release sign-off.

Files for Claude's follow-up review: `tools/evaluation/pr_pilot.py`, `tools/dev/platform_session.py`, `tests/tools/test_pr_pilot.py`, and `tests/tools/test_platform_session.py` in the main checkout.
