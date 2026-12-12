Written retrospectively from the project's work log, traces and reports.

# Phase 3: safeguards

## Goal

Keep plans within the client's evidence, placement and budget limits.

## What was built

| Safeguard | Implementation | Tests in [`test_evidence.py`](../code/tests/test_evidence.py) |
|---|---|---|
| Historical cutoff | [`Corpus.visible`, `records`, `evidence`](../code/campaign_agent/data.py) | `test_latest_snapshot_and_cutoff`, `test_all_scored_retrievals_have_no_future_records`, `test_unknown_future_citation_rejected` |
| Qualifying outcome and snapshots | [`Corpus.metrics`, `latest`](../code/campaign_agent/data.py) | `test_worked_sample_metrics`, `test_zero_outcomes_cannot_produce_finite_cpo`, `test_pooling_does_not_count_duplicate_deliveries` |
| Eligibility and secondary guardrail | [`validate`](../code/campaign_agent/validation.py), [`allocate`](../code/campaign_agent/planning.py) | `test_optimizer_respects_capacity_and_pending_guardrail`, `test_partial_secondary_cannot_pass` |
| Budget, scope and capacity | [`validate`](../code/campaign_agent/validation.py), [`allocate`](../code/campaign_agent/planning.py) | `test_valid_plan_and_capacity_boundary`, `test_scope_caps_accumulate_across_allocations`, `test_bad_arithmetic_and_budget_rejected` |
| Explicit report selection | [`metrics`](../code/campaign_agent/data.py), [`run_case`](../code/campaign_agent/agent.py), [`render`](../code/campaign_agent/render.py), [`validate`](../code/campaign_agent/validation.py) | `test_explicit_authoritative_report_selection`, `test_agent_retains_report_selection_during_finalization` |
| Request-authorized uncertainty bounds | [`apply_bounds`](../code/campaign_agent/bounds.py), [`render`](../code/campaign_agent/render.py), [`validate`](../code/campaign_agent/validation.py) | `test_explicit_fixed_cohort_can_prove_a_pending_limit` |

## Key decisions (with reasons)

Pending values remain null; a request-authorized fixed-cohort worst case can prove a limit without falsely marking the measurement confirmed. Explicit report IDs avoid replacing an authoritative reconciliation with an incompatible newer snapshot.

## Problems encountered

A selected signed report was overwritten by an operational snapshot during finalization. A pending audit was also initially blocked despite a request-authorized bound. Both fixes and limitations are described in [hardening](05_PHASE_HARDENING.md).

## Verification

The tests above cover the stated boundaries. Semantic interpretation of report authority and request wording remains model-dependent; validation is not proof of all marketing claims.

## Outcome

The final workflow combines arithmetic and provenance checks with model review; neither is an official scoring oracle.

The binding-capacity regression fixes the coverage gap in the test suite. The retained run still contains no capacity-bearing funded placements. The rationale and trace flag fixed-cohort authorization for human interpretation.
