# Issues and fixes

- Invalid API credentials: OpenAI returned 401 invalid_api_key; replacing the environment key restored authentication.
- Rate limits: concurrent calls exceeded provider limits. `model.RateLimiter` shares a conservative per-model rolling reservation and respects retry delays.
- Video decoding: a JPEG encoder rejected a non-full-range pixel format. `media.inspect` requests yuvj420p, one encoder thread and avoids sampling the final instant.
- Image-token overestimation: counting base64 transport bytes as text tokens caused excessive throttling and starvation. `model.estimate_tokens` estimates images separately and the limiter uses a fair queue.
- Report selections overwritten: finalization fell back to the newest operational snapshot even after the agent selected a signed report. `agent.run_case` retains explicit selections; `render.render` and `validation.validate` require explicit IDs for differing definitions.
- Fixed-cohort audit: pending status alone blocked a decision despite a request-authorized worst-case proof. `bounds.apply_bounds` checks the quoted assumptions and computes bounds while preserving pending status.
