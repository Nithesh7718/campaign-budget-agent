"""Render model decisions with authoritative arithmetic and record citations.

This runs INSIDE the agent as a tool, before validation and review. It never edits
a CSV or changes selected placements, amounts, tests, or creative decisions.
"""
import copy
import json
from .inputs import request_amount
from .planning import project_value, test_feasibility
from .bounds import apply_bounds


def render(corpus, request, evidence, draft):
    """Materialize canonical calculation fields and citations from a model draft."""
    plan = copy.deepcopy(draft)
    plan['case_id'] = request['case_id']
    refs = {r['source_id']: r for r in plan.get('evidence_refs_json', [])}
    records = {request['case_id']: request}
    for name in ('scopes', 'reference_scopes', 'ads', 'deliveries', 'ad_limits', 'comparisons'):
        for row in evidence[name]:
            for field in ('scope_id', 'ad_id', 'delivery_id', 'limit_id', 'comparison_id'):
                if row.get(field):
                    records.setdefault(row[field], row)
    for tables in evidence['reports'].values():
        for rows in tables.values():
            for row in rows:
                ident = row.get('report_id', row.get('segment_report_id'))
                if ident:
                    records[ident] = row

    def cite(ident):
        """Add a retrieved source when the model omitted its citation."""
        if ident in records and ident not in refs:
            refs[ident] = {'source_id': ident, 'detail': json.dumps(records[ident], ensure_ascii=False, separators=(',', ':'))}

    cite(request['case_id'])
    retrieved = {d['delivery_id'] for d in evidence['deliveries']}
    for metric in plan['decision_metrics_json']:
        ids = metric['delivery_ids']
        if not set(ids).issubset(retrieved):
            raise ValueError('Cannot render unretrieved deliveries')
        for ident in ids:
            reports = [r for r in evidence['reports'][ident]['outcome_reports']
                       if r['stage'] == 'outcome' and r['event'] == request['success_event']]
            if len({r['measurement_definition'] for r in reports}) > 1 and 'outcome_report_ids' not in metric:
                raise ValueError('Conflicting outcome measurement definitions for ' + ident +
                                 '. Call calculate_metrics with explicit governing outcome_report_ids; finalization retains that selection.')
        primary = metric.get('primary', {})
        actual = corpus.metrics(request, ids, contribution_per_outcome_usd=primary.get('contribution_per_outcome_usd'),
                                outcome_report_ids=metric.get('outcome_report_ids'), secondary_report_ids=metric.get('secondary_report_ids'))
        if request['objective'] == 'net_value' and primary.get('status') == 'projected':
            actual['primary'] = project_value(corpus, request, ids, primary['forecast_spend_usd'],
                primary['gross_contribution_per_outcome_usd'], primary.get('incentive_cost_usd', 0), primary.get('round_down', True),
                metric.get('outcome_report_ids'), metric.get('secondary_report_ids'))
        metric['primary'] = dict(primary, **actual['primary'])
        if metric.get('secondary', {}).get('bounds'):
            actual['secondary'] = apply_bounds(request, actual['secondary'], metric['secondary']['bounds'])
        metric['secondary'] = actual['secondary']
        metric['spend_usd'] = actual['spend_usd']
        metric['qualifying_outcomes'] = actual['qualifying_outcomes']
        for ident in actual['source_ids']:
            cite(ident)
        cite(metric['scope']['scope_id'])
    total = sum(a['allocation_usd'] for a in plan['allocations_json'])
    plan['unallocated_budget_usd'] = round(request_amount(request, 'budget_usd') - total, 2)
    for allocation in plan['allocations_json']:
        sid, aid = allocation['scope']['scope_id'], allocation['ad_variant_id']
        cite(sid)
        cite(aid)
        for limit in evidence['ad_limits']:
            if (limit['scope_id'], limit['ad_id']) == (sid, aid):
                cite(limit['limit_id'])
    for comparison in plan['comparisons_json']:
        if comparison.get('status') == 'proposed':
            comparison['comparison_id'] = None
        if comparison.get('status') == 'analyzed':
            cite(comparison.get('comparison_id'))
        elif comparison.get('status') == 'proposed' and all(k in comparison for k in ('arm_media_usd', 'one_time_fees_usd', 'delivery_days', 'reporting_days')):
            comparison.update(test_feasibility(request, comparison['arm_media_usd'], comparison['one_time_fees_usd'], total,
                comparison['delivery_days'], comparison['reporting_days'], comparison.get('result_deadline'), comparison.get('start_date')))
    for creative in plan['creative_recommendations_json']:
        cite(creative.get('ad_variant_id'))
    plan['evidence_refs_json'] = list(refs.values())
    return plan
