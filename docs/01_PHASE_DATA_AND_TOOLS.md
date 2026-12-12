Written retrospectively from the project's work log, traces and reports.

# Phase 1: data and tools

## Goal

Retrieve the client's brief, relevant performance and creative evidence for a request.

## What was built

[`Corpus`](../code/campaign_agent/data.py) reads request CSVs and local SQLite tables; `Corpus.evidence` gathers briefs, scopes, deliveries, reports, limits and comparisons. [`inspect`](../code/campaign_agent/media.py) reads local images, carousels and sampled video frames. [`run_case`](../code/campaign_agent/agent.py) exposes calculation, allocation, feasibility and media tools.

## Key decisions (with reasons)

Filter records by cutoff and retain source IDs to make decisions traceable. Sample original video timestamps for visual evidence; audio transcription is not implemented and frames can miss intervening action.

## Problems encountered

Some catalog media paths contain multiple newline-separated images; media inspection handles carousels. Video decoding issues are described in [hardening](05_PHASE_HARDENING.md).

## Verification

[`test_evidence.py`](../code/tests/test_evidence.py) checks cutoff retrieval across scored requests, sample metrics and local image, carousel and video decoding. The work log records decoding all 28 unique videos using a mocked vision response; that check does not verify model interpretation.

## Outcome

The agent can construct evidence bundles and inspect supplied local media. Exact creative interpretation remains model-dependent.

The later hardening pass introduced a typed [input boundary](../code/campaign_agent/inputs.py) for request values and safe local paths. The original wire representation remains available for prompts and cache fingerprints.
