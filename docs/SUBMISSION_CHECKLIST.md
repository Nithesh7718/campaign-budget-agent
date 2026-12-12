# Submission checklist

Nothing has been uploaded. The challenge requires three uploads: `code.zip` containing code, scored agent traces and evaluation reports; `output.csv`; and `chat_transcript.zip` with `log.txt` and genuine `agent-trace.zip` coding-session exports at the archive root. Exclude dataset/, data/, virtualenvs, node_modules, caches, credentials and build artifacts from code.zip. See `SUBMISSION.md` and `agent_trace_instructions.md`.

The existing transcript archive is a **draft**: its manifest says the genuine raw hosted-chat export was unavailable. Obtain a real export after the session closes and use `python3 code/export_transcript.py --session-export /path/to/export` before submission. Do not fabricate a transcript.

Original artifacts remain outside this clean migration repo. Transfer them securely. Verify checksums with `sha256sum -c` against a trusted checksum file in standard sha256sum format, or compare `sha256sum code.zip output.csv chat_transcript.zip` with the original workspace `checksums.json`. Rebuilding the transcript changes its checksum. Inspect ZIP contents and rerun the evaluator before any manual upload.
