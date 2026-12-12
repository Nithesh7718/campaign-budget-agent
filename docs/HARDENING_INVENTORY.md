# Package inventory before hardening

The audited migration snapshot is 27996bb. The earlier submission archive is a separate retained artifact.

| Area | Entry point or modules | Role |
|---|---|---|
| Generation | code/main.py, campaign_agent/agent.py | Run and checkpoint per-request planning |
| Evidence and policy | data.py, planning.py, bounds.py, validation.py, render.py | Retrieve records and compute and verify decisions |
| Models and media | model.py, media.py, prompts.py | OpenAI transport, local frame sampling and model instructions |
| Evidence of verification | code/evaluation/main.py, code/tests/, tools/audit_verify.py, tools/audit_experiments.py | Evaluate retained artifacts and run offline checks |
| Archives | code/package.py, code/export_transcript.py | Build submission and transcript packages |

Python 3.10+ and the standard library are required. Video uses ffmpeg and ffprobe. OpenAI credentials come from the environment for generation. The audit found duplicated environment templates and historical reports under code/evaluation that can be mistaken for results from current code. Per-request progress prints duplicate trace status. No notebook or unreferenced runnable module was identified.

The ten baseline rows were copied to an ignored workspace outside the repository before edits. They cover spend caps, a test quote, media, authoritative and operational snapshots, pending data, and both fixed-cohort outcomes.

## Removed from the package

- The generated evaluation and usage reports previously under code/evaluation describe the retained run. The phase pages link to the pinned historical revision. New reports belong in the run workspace.
- The duplicate code/.env.example carried defaults that drifted from the repository configuration. The root template lists names with empty values.
- Per-request success prints were removed from the CLI. Request status and review results appear in the trace, and the CLI reports final totals and failures.
