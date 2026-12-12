Written retrospectively from the project's work log, traces and reports.

# Phase 6: full run and cost

## Goal

Generate and assess one plan for every scored request and account for model usage.

## What was built

[`main.py`](../code/main.py) writes the output and traces; [`evaluation/main.py`](../code/evaluation/main.py) writes per-case verdicts and the usage report. The release dataset, output CSV and scored traces are not committed.

## Key decisions (with reasons)

Use validated passing checkpoints for resume and report actual model usage from retained traces. Defaults use GPT-5.4 mini for planning and review and GPT-4.1 for visual inspection; the retained run also includes earlier GPT-4.1 and GPT-4.1 mini calls. See [usage report](https://github.com/Nithesh7718/campaign-budget-agent/blob/34537cd/code/evaluation/usage_report.md).

## Problems encountered

The work log records rate-limit failures and later evidence-selection and fixed-cohort corrections. Affected cases were regenerated through the agent; see [hardening](05_PHASE_HARDENING.md).

## Verification

The [evaluation report](https://github.com/Nithesh7718/campaign-budget-agent/blob/34537cd/code/evaluation/evaluation.md) records 500/500 internal passes. The work log records 23 tests, 500-row coverage and a byte-identical replay from extracted packaged code with retained traces. Official results: not recorded.

## Outcome

The [usage report](https://github.com/Nithesh7718/campaign-budget-agent/blob/34537cd/code/evaluation/usage_report.md) records 2,456 model calls, 21,061,505 tokens and an estimated $37.002992, about $0.074 per request. This covers final retained traces only, excludes superseded development attempts and API probes, ignores cached-token discounts and is not an account billing statement. Current pricing may differ.

The retained `output.csv` predates this hardening pass. The archived Python package is byte-for-byte identical to the files at `34537cd`. The fresh authorized run produced a separate 500-row CSV. It had 497 internal passes and three flagged holds, with 29 material spending differences. See the [hardening results](CHANGELOG_HARDENING.md#authorized-run-and-verification).
