# Hardening changelog

- Input boundary. Validate CSV IDs, dates, amounts and allowed rules before loading requests. Resolve media paths centrally inside the dataset root. Preserve original CSV strings in prompts, tool interfaces and trace hashes. Risk is early rejection of malformed or incompatible releases. Covered by input boundary and release regression tests.
- Plan schema. Define the eight CSV columns as typed model fields and reject malformed core fields before numeric validation. Optional nested challenge extensions remain allowed. Risk is additional repair turns for invalid labels and types. Covered by schema rejection and arithmetic tests.
- Retry and fallback. Use exponential backoff for retryable HTTP errors without a provider delay and retain the eight-attempt ceiling. An exhausted invalid draft or unresolved reviewer produces a flagged hold row, a fallback trace and a nonzero CLI result. Transport and configuration failures still stop generation. Risk is less spend and incomplete comparison coverage until a human or a later run resolves the case. Covered by offline exhaustion and retry tests.
- Trace and uncertainty. Version new trace envelopes, record verifier results for each evaluated draft, and report observed evidence gaps in the trace and the existing rationale column. Bound arithmetic still uses the verified records and quotations. The flag signals that interpreting authorization requires a human. Risk is additional review even for a numerically compliant plan. Covered by the flag and fallback tests.
- Capacity. Add a regression covering both allocator and validator with a non-null capacity that binds before both spend caps. The existing 500-row capacity check remains vacuous because no funded pair had a recorded remaining-capacity limit.
- Typed request access. Reuse validated dates and amounts in calculations while preserving the original request strings in model payloads and cache fingerprints. Caller-constructed requests use the same parsers. Same ten saved proposals pass validation. No allocation change is intended.
- Creative reference compatibility. Accept a nonempty object as well as text for `creative_recommendations_json[].reference`, matching the retained `case_64` shape without rewriting old output. New model recommendations are still prompted to use concise textual references. The regression test accepts the object form and rejects an empty object.

## Offline baseline check

The ten retained cases were 36, 38, 41, 43, 50, 164, 171, 323, 642 and 643. The copied rows stayed outside Git. After input validation, strict schema, and fallback changes, all ten saved proposals passed numeric validation with all eight fields unchanged. After uncertainty annotation, only the rationale changed in cases 642 and 643. The pending measurement and bound-review flags explain these expected differences. No allocation changed in this fixed-proposal check. It omits media-inspection provenance and does not regenerate LLM decisions. The audit ablation now counts fallback rows apart from accepted plans.

The standalone verifier found no implemented-constraint failures in the retained 500 rows. The retained-run audit recorded that the stricter schema accepted 499 rows and rejected `case_64` because its creative reference is an object, while the release guide illustrates a string. The schema now accepts both forms while rejecting an empty object; the prompt continues to request text for newly generated recommendations. This is a compatibility change only: the retained CSV was not edited, and an official scoring result is unavailable.

## Authorized run and verification

The one fresh run used the runtime at `57ed405` before documentation and test-only follow-ups. Its output, reports, traces and comparisons are local workspace artifacts. The retained CSV and original traces are separate. The hardened run produced 500 rows. All 500 satisfy the new schema and the standalone verifier found zero violations in its implemented checks. The internal evaluator passed 497. It failed cases 268 and 456 after invalid plan exhaustion and case 619 after unresolved review. All three held the entire request budget. The standalone numeric pass does not qualify those fallbacks as complete submission rows.

Across the old and new outputs, 29 requests changed placement spending or budget held. The three fallbacks account for three of these. The other 26 involve changed model recommendations, including different placements, holds over unclear placement readiness or pending evidence, and different interpretations of how prior spend relates to an approved cap. The local per-case report records both rationales and all amount changes. Free-text authority and placement judgment remain review items. The diff cannot establish that hardening caused a particular change to a model decision.

| Column | Rows with changed values |
|---|---:|
| case_id | 0 |
| allocations_json | 30 |
| unallocated_budget_usd | 24 |
| decision_metrics_json | 377 |
| creative_recommendations_json | 223 |
| comparisons_json | 183 |
| evidence_refs_json | 500 |
| rationale | 500 |

The allocation column count includes list ordering. Material spending changes use amounts summed by placement. The recorded run used 2,572 successful model calls and 24,814,449 tokens, with an estimated cost of $39.982433 from retained-trace usage. Provider retries that produced no usage record are outside those figures.
