Written retrospectively from the project's work log, traces and reports.

# Phase 4: evaluation

## Goal

Review each plan from retrieved evidence through comparisons and the final constrained decision.

## What was built

[`evaluation/main.py`](../code/evaluation/main.py) reconstructs retrieval, checks case coverage and CSV-to-trace equality, and calls [`validate`](../code/campaign_agent/validation.py). [`run_case`](../code/campaign_agent/agent.py) invokes a semantic reviewer for claims, comparisons, creative grounding and request-specific constraints.

## Key decisions (with reasons)

Separate numeric and structural checks from semantic review because arithmetic alone cannot establish causal claims. The semantic reviewer is fallible and its verdict is not an official challenge score.

## Problems encountered

The work log records a semantic reviewer passing a plan whose rendered metric still used the wrong report. Explicit report selection and cache revalidation were added; see [safeguards](03_PHASE_SAFEGUARDS.md) and [hardening](05_PHASE_HARDENING.md).

## Verification

The retained [evaluation report](https://github.com/Nithesh7718/campaign-budget-agent/blob/34537cd/code/evaluation/evaluation.md) states 500/500 internal passes. The work log records 23/23 tests and 270 matched worked-example metric entries. Run `python3 -m unittest discover -s code/tests -v` with the release dataset; restore the matching `output.csv` and `code/traces/`, then run `python3 code/evaluation/main.py` to reproduce the evaluation without model generation. These inputs are excluded from Git.

## Outcome

A per-case evaluation report and usage report were generated. Independent expert or official scoring results: not recorded.

The [standalone verifier](../tools/audit_verify.py) checks saved outputs without the agent or a model endpoint. Fallback rows receive a review verdict and fail the evaluator. The archived pass count above belongs to the retained run.
