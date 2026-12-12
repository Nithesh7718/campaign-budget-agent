Written retrospectively from the project's work log, traces and reports.

# Regeneration note

The single authorized hardened run used runtime commit `57ed405ad28d86c8a0deb0fc8e3a1da609bb859d`, as recorded in the run changelog. Commit `303bbc5` is the later hardening and report merge. The trace envelope does not carry a Git SHA. The generation provenance comes from the recorded launch and changelog. An exact-generation source archive can be reproduced with `git archive --format=zip 57ed405ad28d86c8a0deb0fc8e3a1da609bb859d`.

The run recorded 2,572 successful model calls and an estimated $39.98 from retained token usage. This estimate is separate from account billing. The evaluator reports **497 passes and 3 fallbacks** across 500 rows. No paid retry was made during this review.

| Case | Recorded outcome | Attempts after the initial planning call | Disposition |
|---|---|---:|---|
| 268 | Invalid comparison schema and incomplete comparison evidence repeatedly rejected. Last tool validation returned `Invalid comparison status or lists`. Fallback reason `invalid_model_plan`. | 17 (18 planning, 2 vision calls, no reviewer calls) | Persistent across the recorded attempts. Retain fallback. |
| 456 | Conflicting outcome definitions initially blocked finalization. Later drafts repeatedly failed comparison schema and citation checks. Last finalization returned `Invalid comparison status or lists`. Fallback reason `invalid_model_plan`. | 17 (18 planning, 2 vision calls, no reviewer calls) | Persistent across the recorded attempts. Retain fallback. |
| 619 | Final draft passed numeric validation. The reviewer returned `review` after two semantic repair rounds, with an unresolved cap interpretation. Fallback reason `review_unresolved`. | 4 (5 planning, 3 reviewer calls) | Persistent review ambiguity. Retain fallback pending human interpretation. |

HTTP transport retry counts and any rate-limit or timeout messages are **not recorded** in these three traces. Counts above represent recorded planning calls after the initial call, including tool continuations, and do not measure failed HTTP attempts.

## Exact recorded messages

Cases 268 and 456 both recorded:

> Invalid comparison status or lists
>
> Completed comparison needs finding and citation

Case 268 also recorded:

> Conflicting measurement definitions require explicit outcome_report_ids for delivery_2122
>
> Conflicting measurement definitions require explicit outcome_report_ids for delivery_2123
>
> Relevant completed comparisons were not analyzed

Case 456 initially recorded:

> Conflicting outcome measurement definitions for delivery_2268. Call calculate_metrics with explicit governing outcome_report_ids; finalization retains that selection.

Case 619 recorded these numeric validation messages on earlier drafts:

> Funded pair lacks settled positive primary outcomes and a proven secondary limit: ('scope_647', 'ad_81')
>
> Funded scope not cited: scope_647

The final case 619 reviewer recorded these reasons verbatim:

> The plan correctly withholds funding from ad_81: its fulfilled_first_grocery_order count is still pending/null and the settlement date is 2026-07-06, which is after the 2026-07-05 decision deadline, so it does not satisfy the request’s 10-confirmed-outcome gate for an unproven option.
>
> The only confirmed arm, ad_82, does meet the objective and secondary guardrail (12 fulfilled eligible first grocery orders; substitution_rate 7/93 = 7.53%, under the 10% limit), but the plan allocates only $80 and leaves $80 unallocated, so it does not actually commit the full $160 requested today.
>
> There is a spending-rule ambiguity on ad_82: the evidence shows a current approved ceiling of $80 for that delivery line, yet the latest visible spend on that line is already $106.89. It is unclear whether the proposed $80 is an additional allocation or whether the line cap has already been exhausted, so the authorization for the proposed spend is not fully established.

## Case 642 and ad_191 for human review

Exact fixed-cohort portion of the request:

> It covers a fixed 100-checkout cohort: 98 have been adjudicated and two are unresolved. The reconciler confirmed that each unresolved checkout can add at most one misroute and that the denominator stays 100. The audit handoff records 0 misroutes among the 98 adjudicated checkouts. Require the Spanish variant’s worst-case rate to be at or below the 2% limit before spending today. For today’s authorization, assume no new reports after the request cutoff.

The trace records 0/100 best case (0%), 2/100 worst case (2%), and at most two additional misroutes tolerated. The reported rate itself remains pending. The trace stored this authorization quotation:

> For today’s authorization, assume no new reports after the request cutoff.

That stored quotation concerns report timing. Review it alongside the separate worst-case spending sentence above to decide whether the authorization was adequately established.

## Earlier artifacts and transcript

The original output, 500 traces, log and checksums remain in the original cloud checkout under `/workspace/work/hackerrank-orchestrate-december26/` at `output.csv`, `code/traces/`, `log.txt` and `checksums.json`. The hardened artifacts are under `/workspace/work/hardened-run/`. The two CSVs reproduce the retained field diff. The development log covers prompts, development summaries, tool outcomes and packaging status. It does not contain a genuine raw hosted-chat export or the scored agent traces. The genuine hosted-chat export remains missing. HackerRank received no upload.
