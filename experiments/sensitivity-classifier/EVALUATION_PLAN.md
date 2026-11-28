# Sensitivity experiment evaluation plan

**For evaluators, not labellers.** Do not share this file with Sanidhya or
Vinayak before both have finished labelling: it describes what the existing
rules predict, which could bias their labels.

## Mapping RiskGraph's five levels to the binary target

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

