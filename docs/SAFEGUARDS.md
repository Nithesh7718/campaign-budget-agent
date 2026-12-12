# Safeguards

| Safeguard | Implementation | Tests |
|---|---|---|
| Historical cutoff | `data.Corpus.visible`, `records`, `evidence` | `test_latest_snapshot_and_cutoff`, `test_all_scored_retrievals_have_no_future_records`, `test_unknown_future_citation_rejected` |
| Qualifying outcomes and latest snapshots | `data.Corpus.metrics`, `latest` | `test_worked_sample_metrics`, `test_zero_outcomes_cannot_produce_finite_cpo`, `test_pooling_does_not_count_duplicate_deliveries` |
| Eligibility and guardrail | `validation.validate`, `planning.allocate` | `test_optimizer_respects_capacity_and_pending_guardrail`, `test_partial_secondary_cannot_pass` |
| Budget, scope and capacity | `validation.validate`, `planning.allocate` | `test_valid_plan_and_capacity_boundary`, `test_scope_caps_accumulate_across_allocations`, `test_bad_arithmetic_and_budget_rejected` |
| Explicit report selection | `data.Corpus.metrics`, `agent.run_case`, `render.render`, `validation.validate` | `test_explicit_authoritative_report_selection`, `test_agent_retains_report_selection_during_finalization` |
| Request-authorized uncertainty bounds | `bounds.apply_bounds`, `render.render`, `validation.validate` | `test_explicit_fixed_cohort_can_prove_a_pending_limit` |

Model selection of appropriate reports and interpretation of request quotes are also reviewed semantically; neither the model nor evaluator is an infallible oracle.
