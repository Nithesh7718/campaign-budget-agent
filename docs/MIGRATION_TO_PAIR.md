# Migration to Pair

1. Clone the private migration repository in Pair and enter its directory: `git clone https://github.com/Nithesh7718/campaign-budget-agent.git && cd campaign-budget-agent`. GitHub authentication with access to the private repository is required.
2. Install Python 3.10+ and ffmpeg/ffprobe. Node is not needed.
3. Copy the official release `dataset/` to the repository root, preserving SQLite files, CSVs, campaign briefs and media. If a separate `data/` corpus is supplied, place it at root as well; this implementation currently reads `dataset/`. These folders are ignored by Git.
4. Configure `OPENAI_API_KEY` in Pair secrets. Optional names: `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_VISION_MODEL`, `OPENAI_JUDGE_MODEL`, `OPENAI_TPM`, `MODEL_PRICES_JSON`. `.env.example` is a reference only and is not automatically loaded.
5. Run `python3 code/main.py --preflight` and `python3 -m unittest discover -s code/tests -v`. For a paid two-request smoke run use `python3 code/main.py --requests sample_marketing_requests.csv --limit 2 --traces work/smoke-traces --output work/smoke.csv --workers 1`.
6. To evaluate existing results without running all 500 again, transfer the original `output.csv` and matching `code/traces/` separately, then run `python3 code/evaluation/main.py`. The dataset fingerprint must match.

Full model runs incur costs; `--resume` validates cache and may rerun invalid cases. Video inspection samples frames and does not transcribe audio. Retained model review is not ground truth. Raw hosted-chat export remains unavailable.
