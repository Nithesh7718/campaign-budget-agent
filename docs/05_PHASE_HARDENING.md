Written retrospectively from the project's work log, traces and reports.

# Phase 5: hardening

## Goal

Make live execution, media inspection and evidence handling reliable enough to finish the run.

## What was built

Shared rate limiting and model adapters in [`model.py`](../code/campaign_agent/model.py), media decoding in [`media.py`](../code/campaign_agent/media.py), and report-selection safeguards in [`agent.py`](../code/campaign_agent/agent.py), [`render.py`](../code/campaign_agent/render.py) and [`validation.py`](../code/campaign_agent/validation.py).

## Key decisions (with reasons)

Use a fair shared per-model queue and estimate image tokens separately from base64 transport size. Checkpoints and resume preserve completed work. Preserve explicit report selection across tool calls and finalization.

## Problems encountered

- OpenAI returned `401 invalid_api_key`; the user replaced the environment key and authentication succeeded.
- Concurrent requests hit `429` rate limits; a shared reservation limiter and provider-requested pauses were added.
- The JPEG encoder rejected a video frame's pixel format; frame extraction now requests `yuvj420p`, one encoder thread and avoids the final instant.
- Treating base64 bytes as text tokens over-throttled vision and starved older requests; image accounting and a fair queue addressed it.
- Finalization overwrote selected signed reports with newer operational snapshots; explicit selections persist and differing definitions require selection.
- A pending secondary audit was initially blocked even when request-authorized worst-case bounds could prove compliance; [`apply_bounds`](../code/campaign_agent/bounds.py) handles that case while retaining pending status.

## Verification

[`test_model_adapter.py`](../code/tests/test_model_adapter.py) covers image token estimation and Responses continuation. [`test_evidence.py`](../code/tests/test_evidence.py) covers report selection and bounds. The work log records all 28 videos decoding with mocked vision output and live smoke cases after the fixes.

## Outcome

The run resumed with cached valid plans and passed the retained evaluation. Provider behavior and model availability can change.

New traces include a version, the verifier result, uncertainty flags and the final decision. The [hardening changelog](CHANGELOG_HARDENING.md) describes the schema, retry and fallback changes and their risks.
