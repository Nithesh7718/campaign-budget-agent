# Architecture

`Corpus.evidence` in `code/campaign_agent/data.py` retrieves briefs, case scopes, deliveries, cutoff-visible outcome and secondary reports, ad limits, comparisons and segment metrics. `Corpus.metrics` calculates qualifying outcomes and guardrail rates. `media.inspect` reads local images and carousels or extracts timestamped MP4 frames with ffmpeg; vision does not transcribe audio and sampling can miss events.

`agent.run_case` gives evidence and tools to the model. Tools include metric queries, budget allocation, fixed-cohort bounds, reservation projections, test feasibility, creative inspection and `finalize_plan`. `render.render` computes canonical arithmetic and citations while preserving model decisions. `validation.validate` checks the plan; a separate semantic model reviews it and can request repairs. `main.py` checkpoints traces and writes the CSV atomically after the run.

Defaults: text planning and semantic review use gpt-5.4-mini via Responses with medium reasoning; image and sampled video frame analysis use gpt-4.1 via Chat Completions. Models are configurable. Early retained traces used different models; see the usage report. No audio analysis is implemented.
