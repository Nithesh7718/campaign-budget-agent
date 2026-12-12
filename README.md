# Campaign decision agent

An OpenAI-powered agent recommends campaign allocations from cutoff-filtered evidence and creative media. A separate evaluator checks the output and traces. See [architecture](docs/ARCHITECTURE.md), [safeguards](docs/SAFEGUARDS.md), [evaluation](docs/EVALUATION.md), and [Pair migration](docs/MIGRATION_TO_PAIR.md).

## Documentation map

The phase pages were written retrospectively; they are not contemporaneous planning documents.

- [00 Overview](docs/00_OVERVIEW.md)
- [01 Data and tools](docs/01_PHASE_DATA_AND_TOOLS.md)
- [02 Agent decisioning](docs/02_PHASE_AGENT_DECISIONING.md)
- [03 Safeguards](docs/03_PHASE_SAFEGUARDS.md)
- [04 Evaluation](docs/04_PHASE_EVALUATION.md)
- [05 Hardening](docs/05_PHASE_HARDENING.md)
- [06 Full run and cost](docs/06_PHASE_FULL_RUN_AND_COST.md)
- [07 Submission and open items](docs/07_SUBMISSION_AND_OPEN_ITEMS.md)
- [Audit](docs/AUDIT.md), [package inventory](docs/HARDENING_INVENTORY.md), and [hardening changelog](docs/CHANGELOG_HARDENING.md)
- [Decisions](docs/DECISIONS.md), [open work](docs/ROADMAP.md), and [Pair migration](docs/MIGRATION_TO_PAIR.md)

## Layout and dependencies

`code/main.py` runs the agent; `code/campaign_agent/` contains retrieval, tools, validation and prompts; `code/evaluation/main.py` evaluates; `code/tests/` contains tests; `code/package.py` and `code/export_transcript.py` package artifacts. `problem_statement.md` specifies the contract. The release `dataset/` and generated outputs and traces are excluded from Git.

Requires Python 3.10+, standard library only, plus ffmpeg and ffprobe for video. Tested with Python 3.12.14 and ffmpeg 7.1.5. Node v24.22.3 was present but is not required by this Python application. No pip install is required. Model access requires an OpenAI API key. The application reads environment variables directly; it does not load .env files.

## Setup and commands

Place the challenge-provided dataset at `dataset/` beside `code/`. Set `OPENAI_API_KEY` securely as an environment variable. The names in `.env.example` are a reference. Set the key and only the optional overrides you intend to use.

```sh
python3 code/main.py --preflight
python3 -m unittest discover -s code/tests -v
python3 code/main.py --requests sample_marketing_requests.csv --limit 2 --traces work/smoke-traces --output work/smoke.csv --workers 1
```

The smoke command makes paid API calls. Full generation is `python3 code/main.py --dataset dataset --output output.csv --workers 3`; do not run it unintentionally. `--resume` reuses validated passing traces. Evaluate an existing full run with `python3 code/evaluation/main.py --dataset dataset --output output.csv`; it requires the corresponding `code/traces/`. A fresh clone does not contain the existing output or traces; transfer them separately from the original workspace if needed.

## Operational behavior

The loader validates request fields before tool execution. A typed schema checks plan fields before the arithmetic verifier. Invalid drafts return to the model within a bounded tool loop. When the loop cannot validate a plan or resolve semantic review, the fallback holds all spend, records its reason in the rationale and trace, and makes the CLI exit nonzero. An unrecovered transport error stops CSV generation. Use fresh output and trace paths for new runs, keeping the previous artifacts available for review.

`tools/audit_verify.py` checks an existing CSV against the dataset without API calls. `tools/diff_predictions.py` compares two generated CSVs locally. See the [hardening changelog](docs/CHANGELOG_HARDENING.md) for tests and known limits.

## Inputs and output

The supplied `dataset/` contains `marketing_requests.csv`, SQLite evidence tables, `campaign_briefs/`, and `media/`. `data/` is excluded if supplied separately; the current code reads `dataset/`, not `data/`. Output is a UTF-8 CSV with exact ordered columns:

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

Each `_json` column is an array of objects; use null for unknown and zero for measured zero. The original full run contained 500 rows. See `dataset/output_json.md` in the supplied release and `problem_statement.md` for details.
