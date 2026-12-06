# Deterministic decision policy v1

Preliminary BLOCK: a new anonymous sensitive path whose finding risk_after is >=61.
With new paths, REVIEW thresholds (risk_after >=41 or risk_delta >=21) also use the
affected finding scores. Without new paths, they use the surface summary scores.
Incomplete/LOW/MEDIUM extraction evidence requires at least REVIEW in either case.
ALLOW: no applicable review/block condition. Failed requests return a structured
FAILED response with REVIEW, never ALLOW.

| Preliminary | CONFIRMED | REJECTED | INCONCLUSIVE / ERROR | NOT_RUN |
|---|---|---|---|---|
| BLOCK | BLOCK | BLOCK | BLOCK | BLOCK |
| REVIEW | BLOCK | REVIEW | REVIEW | REVIEW |
| ALLOW | BLOCK | ALLOW | REVIEW | ALLOW |

A 401/403 rejects the tested anonymous-access hypothesis. It does not disprove all
static evidence. A 200 confirms only when the shipped marker body matches and the
registered commit/image identity matches. Other responses and timeouts are
inconclusive/error. Cleanup failure invalidates confirmation.

The generic `/sandbox-demonstration/` operation leaves the source scan's final
verdict unchanged. `/validation` applies the policy only to a registered source-bound
fixture. AI status never changes risk, extraction confidence, or verdict.

Both before and after component scores are exposed. Categories use 0–20 LOW,
21–40 MODERATE, 41–60 MEDIUM, 61–80 HIGH, 81–100 CRITICAL. The existing Customer
golden fixture deliberately labels CRITICAL (22→91); default analyzer policy labels
Customer HIGH (18→87). The runnable Payment fixture is CRITICAL and yields 22→91
without changing policy weights or falsifying Customer classification.

Scoring implementation `1.1.0` keeps policy `1.0.0` weights and thresholds unchanged.
Summary before/after scores each select the highest coherent state from the supplied
revision's IR surface, which can be a changed subset rather than the whole repository.
Finding scores compare the same route/resource pair before and after. When new paths
exist, BLOCK/REVIEW thresholds and their reason codes use these finding scores, so an
unrelated existing exposure cannot turn a lower-risk new finding into BLOCK. The
surface summary can remain unchanged while a new finding has a positive delta.

`risk_result.scoring_version` records the implementation separately from the policy;
platform scan identity includes it. Older evidence remains historical evidence and
must not be overwritten or relabeled as output from the corrected implementation.
