# Recorded decisions

This page summarizes decisions evidenced by the implementation and work log; it is not a contemporaneous planning document.

- Use cutoff-filtered, read-only evidence and source IDs so claims can be checked: [data and tools](01_PHASE_DATA_AND_TOOLS.md).
- Let the model interpret the request and select evidence; calculate metrics and budget constraints with tools: [agent decisioning](02_PHASE_AGENT_DECISIONING.md).
- Keep pending measurements distinct from measured zero and permit bounded authorization only under the request's stated assumptions: [safeguards](03_PHASE_SAFEGUARDS.md).
- Review arithmetic and provenance independently from model-based semantic assessment: [evaluation](04_PHASE_EVALUATION.md).
- Retain cached validated traces to resume expensive runs; keep generated outputs and dataset out of Git: [full run and cost](06_PHASE_FULL_RUN_AND_COST.md).
- Disclose the missing raw chat export instead of fabricating a replacement: [submission and open items](07_SUBMISSION_AND_OPEN_ITEMS.md).
