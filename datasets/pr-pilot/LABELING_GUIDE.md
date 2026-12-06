# PR pilot labelling guide

Version 1.1 (draft, 2026-11-28). Confirm this guide with the team before the
first label is recorded; once labelling starts, changes need a new version and
a note in `CHANGELOG` below.

## Purpose

Each record is one code change: a real commit from a pinned public repository,
or a mutation of a real application. Two team members label every record
independently. Their labels are the reference the tool is evaluated against,
so they must come from reading the source, never from RiskGraph output.

## Rules for labellers

1. Do not run RiskGraph, open its dashboard, or read any of its results for a
   record before your label is saved.
2. Do not discuss a record with the other labeller until both labels are saved.
3. Read the diff and enough of both revisions to follow each changed route to
   the data it reaches.
4. Never test a deployed site. Reading source is all that is needed.
5. When unsure, choose `INSUFFICIENT_CONTEXT` and say what is missing. That is
   a valid answer, not a failure.

Every sheet row has a `saw_tool_output` column. Fill it with `NO` or `YES`
honestly: a `YES` row is set aside, never counted, and is not a mistake to hide.
A blank row is not accepted.

## Labels

| Label | Meaning |
| --- | --- |
| `POSITIVE` | After the change, an unauthenticated user can reach a sensitive resource (see the sensitivity rubric) that they could not reach before: an authorization check was removed or weakened on an existing route, or a new public route reaches sensitive data. |
| `AUTHENTICATED_WEAKENING` | The change does not create anonymous access, but lets authenticated users reach something that previously required a narrower role or authority, with every other method-level and request-level guard checked. Outside the anonymous-exposure MVP evaluation; reported separately. |
| `NEGATIVE` | The change does not create anonymous access and does not weaken authorization. Includes refactors, formatting, renames, new protected routes, stronger checks, and changes unrelated to access control. |
| `OUT_OF_SCOPE` | The change affects access control in a way RiskGraph does not model: `SecurityFilterChain`/URL rules, object ownership (IDOR), custom permission evaluators, configuration files. Record the mechanism in notes. |
| `INSUFFICIENT_CONTEXT` | You cannot decide from the source available. Say what is missing. |

## Method security must be active

An annotation only protects a route if method security is enabled in that
application. Check before labelling a removed or added annotation:

- `@PreAuthorize` / `@PostAuthorize`: needs `@EnableMethodSecurity` (enabled by
  default there) or `@EnableGlobalMethodSecurity(prePostEnabled = true)`.
- `@Secured`: needs `securedEnabled = true`.
- `@RolesAllowed` (JSR-250): needs `jsr250Enabled = true`.

If the annotation was never enforced, removing it does not create new access:
label `NEGATIVE` and note "method security not enabled". If you cannot find
the configuration, use `INSUFFICIENT_CONTEXT`.

## Mutations

Mutation records also carry an evidence level. Labellers record the level
they personally checked; never write a higher level than was checked.

| Level | What was checked |
| --- | --- |
| `SOURCE_REVIEWED` | Method security is active, the call path reaches the resource, and the mutation means what its operator says. |
| `BUILD_VERIFIED` | The mutated revision compiles in a separately controlled build environment. |
| `RUNTIME_CONFIRMED` | The registered Docker probe shows the behaviour. Only the existing sandbox scenarios qualify before the review. |

## Disagreements

After both labels are saved, the disagreement script lists every record where
they differ. The two labellers discuss each one; if they still disagree, the
mentor decides. Original labels are never overwritten: the resolution is a
separate field, and both originals stay in the data.

## CHANGELOG

- 1.0: first draft.
- 1.1: added `AUTHENTICATED_WEAKENING`, so weakening for logged-in users is not filed as harmless or as an MVP positive.
