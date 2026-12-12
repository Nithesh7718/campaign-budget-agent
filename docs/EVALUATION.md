# Evaluation

`code/evaluation/main.py` reconstructs evidence, checks trace equality and request coverage, and calls `validation.validate` for calculations, citations, cutoff, budgets, eligibility, caps and comparison structure. The separate semantic reviewer assesses whether comparison findings, creative claims, test designs and client constraints follow from evidence. Semantic review is model-based and fallible; passing is not an official HackerRank score.

The retained final run reported 500/500 internal evaluations and 23/23 tests. The worked-example regression matched 270 metric entries. Reports are in `code/evaluation/`; the 500 traces and generated output were excluded from Git and must be transferred separately to reproduce full evaluation without paid generation.

Run `python3 -m unittest discover -s code/tests -v` with the release dataset present. Run `python3 code/evaluation/main.py` after restoring `output.csv` and matching `code/traces/`. A full regeneration calls paid models and is nondeterministic.
