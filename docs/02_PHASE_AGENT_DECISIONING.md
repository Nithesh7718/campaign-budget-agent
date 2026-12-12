Written retrospectively from the project's work log, traces and reports.

# Phase 2: agent decisioning

## Goal

Turn retrieved evidence into an allocation, creative recommendation and comparison where warranted.

## What was built

[`run_case`](../code/campaign_agent/agent.py) coordinates model tool calls, validation, semantic review and repairs. [`allocate`, `project_value` and `test_feasibility`](../code/campaign_agent/planning.py) calculate allocation and future-test arithmetic. [`render`](../code/campaign_agent/render.py) supplies calculated metrics and citations before validation.

## Key decisions (with reasons)

The model interprets the request and selects evidence; deterministic tools compute arithmetic. Finalization preserves the proposed funding and creative decisions while grounding metrics and citations. Proposed test costs are separate from rollout allocations. See [decisions](DECISIONS.md).

## Problems encountered

The first live draft repeatedly failed net-value validation without actionable expected values. The work log records adding signed-contribution calculator inputs and clearer validation feedback; see [`metrics`](../code/campaign_agent/data.py) and [`validate`](../code/campaign_agent/validation.py).

## Verification

[`test_evidence.py`](../code/tests/test_evidence.py) covers capacity, test cost and timing, reservation economics and preservation of decisions during rendering. Live case traces are retained outside Git.

## Outcome

The output contract is the eight-column CSV defined in [README](../README.md#inputs-and-output). Model outputs and economic forecasts remain uncertain and need evidence review.

The [plan boundary](../code/campaign_agent/schema.py) checks core fields before arithmetic. Exhausted invalid drafts or unresolved review now return a flagged hold decision. See the [hardening changelog](CHANGELOG_HARDENING.md).
