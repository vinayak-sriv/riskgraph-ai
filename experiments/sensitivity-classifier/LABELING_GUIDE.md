# Resource-sensitivity labelling guide

Version 1.0 (draft, 2026-11-27). Confirm with the team before labelling
starts; later changes need a new version and a CHANGELOG entry.

## Purpose

Each record describes one persisted resource (a JPA `@Entity`, Spring Data
`@Document`, or similar) from a pinned public repository: its class name,
package, field names and field types. Two team members label each record
independently. The labels train and evaluate an experimental classifier that
never affects RiskGraph verdicts.

## Rules for labellers

1. Use only what the record shows: names, field names and types, package.
   Never look up or use real data values.
2. Do not look at RiskGraph's own sensitivity rules (`sensitivity-policy.yml`)
   or any classifier output before your label is saved.
3. Do not discuss a record with the other labeller until both labels are saved.
4. Judge what a typical stored row of this resource would contain, not the
   worst case for any application ever.

Every sheet row has a `saw_tool_output` column. Fill it with `NO` or `YES`
honestly: a `YES` row is set aside, never counted, and is not a mistake to hide.
A blank row is not accepted.

## Labels

| Label | Use when a typical row contains any of |
| --- | --- |
| `SENSITIVE` | Credentials, secrets, tokens, password hashes · payment or bank data, transactions tied to a person · personal contact or identity data (address, phone, email, date of birth, national ID) · health data · user accounts, roles, permissions · private messages · precise location history · HR, legal or disciplinary records |
| `ORDINARY` | Reference or catalogue data (categories, product listings, pet types, countries) · public content · configuration lookups · aggregate statistics with no individual in them · a person's name alone in a public directory role (e.g. a vet listed by name and speciality) |
| `INSUFFICIENT_CONTEXT` | The name and fields do not decide it. Example: `Account` with only `id` and `name` could be a login, a bank account or a ledger category. Say what is missing. |

Mixed records follow the most sensitive field: `Owner` with `address` and
`telephone` is `SENSITIVE` even though `Pet` next to it is `ORDINARY`.

## Mapping to RiskGraph's five levels

Fixed before any labelling so the comparison with the existing rules is fair:

| RiskGraph level | Binary target |
| --- | --- |
| `LOW`, `MODERATE` | `ORDINARY` |
| `MEDIUM`, `HIGH`, `CRITICAL` | `SENSITIVE` |

This matches the graph engine, which treats `MEDIUM` and above as sensitive.
Under this mapping the bundled rules label every repository-backed resource
`SENSITIVE` (matches are HIGH/CRITICAL, the fallback is MEDIUM), so they act as
an always-sensitive baseline. Results must therefore report sensitive-resource
recall and ordinary-resource specificity separately. **Team to confirm this
mapping before the first label.**

## CHANGELOG

- 1.0: first draft.
