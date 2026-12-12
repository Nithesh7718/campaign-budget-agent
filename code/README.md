# Campaign evidence agent

An OpenAI agent interprets each marketing request, examines the brief and cutoff-filtered SQLite records, calls local creative vision tools, and produces a campaign plan. Python performs exact arithmetic and independently validates evidence, budgets, eligibility, spending/capacity limits, and metric status. A separate model reviews causal claims, request-specific conditions, creative grounding, and future-test feasibility.

## Setup and run

Python 3.10+ and system `ffmpeg`/`ffprobe` are required. No Python packages need installation. Extract this archive as `code/` beside the unchanged supplied `dataset/`. Securely configure `OPENAI_API_KEY` in the environment. Optional model settings are listed in the repository-root `.env.example`; the application reads environment variables, not a dotenv file. Do not put credentials in code or archives.

From the repository root:

```sh
python3 code/main.py --preflight
python3 -m unittest discover -s code/tests -v
python3 code/main.py --dataset dataset --output output.csv --workers 3
python3 code/evaluation/main.py --dataset dataset --output output.csv
```

The generation command writes the CSV atomically only after every request has a structurally valid plan. A failed run leaves completed traces and exits nonzero; fix the issue and rerun with `--resume`. Resume requires matching dataset and request fingerprints. Delete selected trace files to regenerate cases after changing models or implementation. Review evaluator failures before submission; the generator does not conceal semantic reviewer disagreements. To experiment on examples, use `--requests sample_marketing_requests.csv` with separate `--traces` and `--output` paths. `--limit` is for development only; do not use it for submission.

Use repeatable `--rerun-case CASE_ID` with `--resume` to regenerate cases identified by review without manually editing predictions. Nonpassing and incomplete cases are always retried. Keep a copy of any superseded trace you need for development history. Cost reports describe calls retained in the final prediction traces, not all development experiments or an account billing statement.

## Evidence and creative reasoning

Retrieval is case-scoped and includes the campaign brief, eligible and rejected scopes, deliveries visible at `as_of`, all visible outcome snapshots and definitions, secondary windows, currently effective limits, and completed comparisons. Explicitly referenced peer delivery extracts are retrieved by ID. Completed tests expand to every available arm delivery. Latest snapshots are selected independently per event and delivery; null counts remain unknown. Exact matching qualifying events are used by the calculator, while the model reads definitions and signed economic terms. Pooling must be explicitly requested for comparable deliveries. Partial secondary windows cannot authorize rollout.

When report definitions differ, the model can select `outcome_report_ids` or `secondary_report_ids` for the governing signed/cohort measurement instead of a newer incompatible operational export. The numeric tool still enforces cutoff, event, delivery and metric identity. The independent reviewer checks the authority/window choice against the request. No report authority is inferred from hardcoded case labels.

For an explicitly authorized fixed-cohort worst-case decision, a separate bounds tool uses quoted request evidence for the fixed denominator, adjudicated/unresolved counts and observed events. It verifies the denominator against the retrieved audit, computes conservative bounds and tolerated additional events, and can establish `meets_limit=true` while the actual measured rate remains `null`/`pending`. This exception requires a proven bound and request authorization; ordinary pending secondary reports still cannot fund rollout. Bounds selected through the tool persist into allocation and finalization and are independently recomputed.

The agent can read original local JPGs and sample original MP4 frames with timestamp labels, including a requested served window. The vision result records file hashes, inspected bounds, observed details and uncertainties. This version does not transcribe audio and can miss action between sampled frames; it must not make audio claims. A narrower window inspection can resolve a specific scene. There is no persistent vision cache shared between cases, avoiding accidental window or cutoff contamination.

Comparison reasoning distinguishes whole-ad bundles from isolated creative changes. Both arms, their qualifying outcomes, costs and secondary limits are required. Future tests include changed and held-fixed elements and a switching rule; prices and result dates are evaluated when the request supplies them. Proposed test spending is separate from current rollout and does not reduce the contract's unallocated budget.

The allocation helper ranks only candidates selected by the model, uses observed marginal yield, and fills room subject to scope/ad/capacity caps. For contribution decisions it ranks incremental contribution per dollar and excludes nonpositive returns. It does not infer request-specific minimum sample or transferability conditions. The feasibility helper sums both arms plus one-time fees and calculates a result date after delivery and reporting delays; its full arithmetic can be rechecked by the validator.

Full-budget reservations are different from divisible marginal allocations. The projection helper uses each alternative's reservation price and historical qualifying outcomes per dollar, floors whole outcomes when requested, deducts the per-order incentive once, then subtracts the booking price. Such metrics are labeled projected and remain tied to settled historical secondary evidence. The model must choose at most one alternative when required, using signed terms available at the cutoff.

## Evaluation and reproducibility

`evaluation/main.py` independently reconstructs retrieval from input files and compares it with the trace. It verifies CSV coverage and exact headers, output-to-trace equality, finite values, source IDs, metrics, mature secondary status, scope/ad/capacity limits, budget conservation, completed comparison coverage and creative inspections. Semantic review assesses matters not settled by arithmetic, including causal identification, contribution terms, minimum samples, uncertainty and test feasibility. It is not an official scoring oracle. See `tests/` for cutoff, snapshot, zero/pending and budget/capacity regression checks.

Traces contain the request, retrieved evidence, model tool calls, tool results, vision observations, final plan, independent judge verdict and API usage. They exclude API keys and base64 media. They can contain public challenge creative text. Reports contain one verdict per case and full-run model calls/tokens and estimated costs. Default pricing is configurable and must be checked against current provider pricing.

The `finalize_plan` agent tool renders exact metrics and record citations from the model-selected delivery IDs and contribution terms, and reconciles arithmetic before validation. It preserves funding amounts, scope selection, creative choices and comparison designs. The independently reviewed rendered plan is the plan written by the CSV writer. This is an agent calculation tool, not a CSV correction pass.

Model outputs remain nondeterministic. Defaults are `gpt-5.4-mini` with medium reasoning for planning and review through the Responses API, and `gpt-4.1` at temperature zero for vision through Chat Completions. Some early successful cases may use GPT-4.1 planning and GPT-4.1-mini review; the actual per-case models are recorded in traces and usage reports. Responses tool continuations preserve server conversation state by response ID. The supplied sample outputs are never loaded by the runtime. Model failures are not replaced with fabricated predictions. An API key and funded provider account are required to produce the 500-row submission.

All workers share a conservative rolling token reservation limiter (initially 280000 per model per minute, then 65% of the provider-reported limit). `OPENAI_TPM` can set a fixed hard ceiling instead. Provider-requested delays pause all workers for that model. Incremental checkpoints preserve tool activity if a request fails. `--resume` reruns incomplete and nonpassing cases while reusing completed passing plans.

Resume also reruns independent numeric/provenance validation on every cached plan, so code fixes can invalidate affected cached results. Mixed outcome measurement definitions require explicit governing report IDs. Selections made through the metric tool persist into finalization rather than being silently replaced by the default latest snapshot. The limiter estimates image inputs separately from base64 transport size and uses a fair queue per model.

## Packaging

After the full run and evaluator pass, export the completed coding conversation according to the repository's `agent_trace_instructions.md` and create `agent-trace.zip` beside `log.txt`. Then run `python3 code/package.py --destination /path/to/output`. Packaging refuses to call a source-only build a finished submission, refuses missing or failing predictions, and requires the coding-session trace archive. It excludes the corpus, credentials, caches and installed dependencies. A development snapshot can be created explicitly with `--source-only`.

`python3 code/export_transcript.py --session-export /path/to/completed-session.jsonl` packages selected genuine exports and the development log. Repeat `--session-export` for multiple relevant files. The hosted environment used here does not expose a raw coding-session export or a local Codex sessions directory. In that situation `--allow-missing-export` creates a transparent missing-export manifest, not a fabricated raw trace. Add a genuine completed-conversation export when available before final upload. The scored campaign-agent traces in `code.zip` are separate from the coding-session transcript.
