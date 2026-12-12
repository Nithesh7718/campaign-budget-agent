"""Independent structural and numeric checks, separate from generation."""
import math
from collections import defaultdict
from .planning import test_feasibility, project_value
from .bounds import apply_bounds

FIELDS = ['case_id', 'allocations_json', 'unallocated_budget_usd', 'decision_metrics_json',
          'creative_recommendations_json', 'comparisons_json', 'evidence_refs_json', 'rationale']
JSON_FIELDS = [x for x in FIELDS if x.endswith('_json')]


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def close(a, b):
    return (a is None and b is None) or (number(a) and number(b) and abs(a-b) <= max(.015, abs(b)*.001))


def source_ids(evidence):
    result = {evidence['request']['case_id'], evidence['request']['campaign_id']}
    for name in ('scopes', 'reference_scopes', 'ads', 'deliveries', 'ad_limits', 'comparisons'):
        for row in evidence[name]:
            result.update(str(v) for k,v in row.items() if k.endswith('_id') and v is not None)
    for records in evidence['reports'].values():
        for rows in records.values():
            for row in rows:
                result.update(str(v) for k,v in row.items() if k.endswith('_id') and v is not None)
    return result


def validate(corpus, request, evidence, plan, inspected=None):
    errors = []
    if not isinstance(plan, dict):
        return ['Plan must be an object']
    for field in FIELDS:
        if field not in plan:
            errors.append('Missing field: ' + field)
    for field in JSON_FIELDS:
        if not isinstance(plan.get(field), list) or any(not isinstance(x, dict) for x in plan.get(field, [])):
            errors.append(field + ' must be an array of objects')
    if errors:
        return errors
    if plan['case_id'] != request['case_id']:
        errors.append('Wrong case_id')
    if not isinstance(plan['rationale'], str) or not plan['rationale'].strip():
        errors.append('Missing rationale')
    available_ids = source_ids(evidence)
    refs = set()
    for ref in plan['evidence_refs_json']:
        sid = ref.get('source_id')
        if sid not in available_ids:
            errors.append('Unknown or unretrieved citation: ' + str(sid) + '. Cite the catalog ad_id for media, not a filename or tool-call label.')
        if not ref.get('detail'):
            errors.append('Citation lacks supporting detail')
        refs.add(sid)
    if not refs:
        errors.append('No evidence citations')
    scopes = {s['scope_id']: s for s in evidence['scopes']}
    limits = {(l['scope_id'], l['ad_id']): l for l in evidence['ad_limits']}
    delivered = {d['delivery_id']: d for d in evidence['deliveries']}
    metrics = {}
    computed = {}
    for metric in plan['decision_metrics_json']:
        try:
            key = (metric['scope']['scope_id'], metric['ad_variant_id'])
            ids = metric['delivery_ids']
            if any(i not in delivered or (delivered[i]['scope_id'], delivered[i]['ad_id']) != key for i in ids):
                errors.append('Metrics reference an unretrieved or different ad/scope delivery')
                continue
            for ident in ids:
                records = [r for r in evidence['reports'][ident]['outcome_reports']
                           if r['stage'] == 'outcome' and r['event'] == request['success_event']]
                if len({r['measurement_definition'] for r in records}) > 1 and not metric.get('outcome_report_ids'):
                    errors.append('Conflicting measurement definitions require explicit outcome_report_ids for ' + ident)
            actual = corpus.metrics(request, ids, outcome_report_ids=metric.get('outcome_report_ids'),
                                    secondary_report_ids=metric.get('secondary_report_ids'))
            if metric.get('secondary', {}).get('bounds'):
                actual['secondary'] = apply_bounds(request, actual['secondary'], metric['secondary']['bounds'])
                if metric['secondary'].get('bounds') != actual['secondary']['bounds']:
                    errors.append('Incorrect fixed-cohort bound calculation')
                if metric['secondary'].get('authorization_basis') != 'fixed_cohort_bound':
                    errors.append('Bounded authorization must declare its basis')
            for part in ('primary', 'secondary'):
                if metric[part]['name'] != actual[part]['name']:
                    errors.append('Wrong metric name for ' + str(key))
                if metric[part].get('unit') != actual[part]['unit']:
                    errors.append('Wrong metric unit for ' + str(key))
                if part == 'primary' and request['objective'] == 'net_value':
                    contribution = metric[part].get('contribution_per_outcome_usd')
                    if metric[part].get('status') == 'projected':
                        projected = project_value(corpus, request, ids, metric[part]['forecast_spend_usd'],
                            metric[part]['gross_contribution_per_outcome_usd'], metric[part].get('incentive_cost_usd', 0),
                            metric[part].get('round_down', True), metric.get('outcome_report_ids'), metric.get('secondary_report_ids'))
                        for field, value in projected.items():
                            if field != 'economic_formula' and metric[part].get(field) != value:
                                errors.append('Incorrect projected economic field: ' + field)
                        actual['primary'] = projected
                    elif metric[part].get('value') is None and contribution is None:
                        pass  # Unknown signed terms cannot authorize spending.
                    elif not number(contribution) or not metric[part].get('economic_formula'):
                        errors.append('net_value needs a contribution and economic_formula')
                    elif actual['qualifying_outcomes'] is not None:
                        actual['primary']['value'] = actual['qualifying_outcomes'] * contribution - actual['spend_usd']
                        actual['primary']['status'] = 'confirmed'
                if not close(metric[part].get('value'), actual[part]['value']):
                    errors.append('Incorrect ' + part + ' value for ' + str(key) + '; expected ' + str(actual[part]['value']))
                if metric[part].get('status') != actual[part]['status']:
                    errors.append('Incorrect ' + part + ' status for ' + str(key) + '; expected ' + actual[part]['status'])
            for field in ('operator', 'limit', 'meets_limit'):
                if metric['secondary'].get(field) != actual['secondary'][field]:
                    errors.append('Incorrect secondary ' + field + ' for ' + str(key))
            if not set(actual['source_ids']).issubset(refs):
                errors.append('Metric evidence missing from citations for ' + str(key) + ': ' + ','.join(sorted(set(actual['source_ids']) - refs)))
            if key in metrics:
                errors.append('Duplicate ad/scope metric; explicitly pool or select evidence')
            metrics[key], computed[key] = metric, actual
        except (KeyError, TypeError, ValueError) as exc:
            errors.append('Malformed metric: ' + str(exc))
    total = 0
    scope_totals, pair_totals = defaultdict(float), defaultdict(float)
    for allocation in plan['allocations_json']:
        try:
            sid, aid, amount = allocation['scope']['scope_id'], allocation['ad_variant_id'], allocation['allocation_usd']
            if not number(amount) or amount <= 0:
                errors.append('Allocation must be positive finite USD')
                continue
            key = (sid, aid)
            total += amount
            scope_totals[sid] += amount
            pair_totals[key] += amount
            if sid not in scopes or scopes[sid]['eligible'] != 1:
                errors.append('Ineligible or foreign scope: ' + str(sid))
            ad = corpus.ads.get(aid, {})
            if ad.get('ad_source') != 'campaign' or ad.get('campaign_id') != request['campaign_id']:
                errors.append('Cannot fund peer or wrong campaign ad: ' + str(aid))
            actual = computed.get(key)
            if actual is None:
                errors.append('Funded pair lacks verifiable metrics: ' + str(key))
            elif actual['primary']['status'] not in ('confirmed', 'projected') or actual['qualifying_outcomes'] is None or actual['qualifying_outcomes'] <= 0 or actual['secondary']['meets_limit'] is not True:
                errors.append('Funded pair lacks settled positive primary outcomes and a proven secondary limit: ' + str(key))
            elif request['objective'] == 'net_value' and (actual['primary']['value'] is None or actual['primary']['value'] <= 0):
                errors.append('Cannot fund nonpositive net value')
            elif actual['primary']['status'] == 'projected' and not close(amount, actual['primary']['forecast_spend_usd']):
                errors.append('Funded reservation amount differs from economic forecast')
            if sid not in refs:
                errors.append('Funded scope not cited: ' + sid)
        except (KeyError, TypeError) as exc:
            errors.append('Malformed allocation: ' + str(exc))
    for sid, amount in scope_totals.items():
        cap = scopes.get(sid, {}).get('max_spend_usd')
        if cap is not None and amount > cap + .01:
            errors.append('Exceeded scope cap: ' + sid)
    for key, amount in pair_totals.items():
        limit = limits.get(key)
        if limit:
            if limit['max_spend_usd'] is not None and amount > limit['max_spend_usd'] + .01:
                errors.append('Exceeded ad spend cap: ' + str(key))
            actual = computed.get(key)
            if actual and limit['remaining_capacity'] is not None:
                if actual['spend_usd'] <= 0 or amount * actual['qualifying_outcomes'] / actual['spend_usd'] > limit['remaining_capacity'] + .001:
                    errors.append('Exceeded remaining fulfillment capacity: ' + str(key))
            if limit['limit_id'] not in refs:
                errors.append('Funded ad limit not cited: ' + limit['limit_id'])
    remainder = plan['unallocated_budget_usd']
    if not number(remainder) or remainder < 0 or abs(total + remainder - float(request['budget_usd'])) > .011:
        errors.append('Budget does not reconcile to request')
    comparisons = defaultdict(set)
    for row in evidence['comparisons']:
        comparisons[row['comparison_id']].add(row['arm_id'])
    analyzed = set()
    for comparison in plan['comparisons_json']:
        try:
            for field in ('arms', 'varied', 'held_fixed'):
                if not comparison[field] or not isinstance(comparison[field], list) or any(not isinstance(x, str) for x in comparison[field]):
                    errors.append('Comparison needs nonempty string lists: ' + field)
            if len(comparison['arms']) < 2:
                errors.append('Comparison requires at least two arms')
            if comparison['status'] == 'analyzed':
                cid = comparison['comparison_id']
                analyzed.add(cid)
                if cid not in comparisons or set(comparison['arms']) != comparisons[cid]:
                    errors.append('Completed comparison ID/arms do not match retrieved design')
                if not comparison.get('finding') or cid not in refs:
                    errors.append('Completed comparison needs finding and citation')
            elif comparison['status'] == 'proposed':
                if comparison['comparison_id'] is not None or not comparison.get('decision_rule'):
                    errors.append('Proposed test needs null ID and switching rule')
                if 'estimated_cost_usd' in comparison:
                    cost = comparison['estimated_cost_usd']
                    if not number(cost) or cost < 0 or not close(comparison.get('available_for_test_usd'), remainder) or comparison.get('fits_budget') != (cost <= remainder):
                        errors.append('Incorrect test budget feasibility')
                if all(f in comparison for f in ('arm_media_usd', 'one_time_fees_usd', 'delivery_days', 'reporting_days')):
                    try:
                        feasible = test_feasibility(request, comparison['arm_media_usd'], comparison['one_time_fees_usd'],
                            total, comparison['delivery_days'], comparison['reporting_days'],
                            comparison.get('result_deadline'), comparison.get('start_date'))
                        for field, value in feasible.items():
                            if comparison.get(field) != value:
                                errors.append('Incorrect test feasibility field: ' + field)
                    except (ValueError, TypeError) as exc:
                        errors.append('Invalid test feasibility inputs: ' + str(exc))
            else:
                errors.append('Unknown comparison status')
        except (KeyError, TypeError) as exc:
            errors.append('Malformed comparison: ' + str(exc))
    if set(comparisons) - analyzed:
        errors.append('Relevant completed comparisons were not analyzed')
    for creative in plan['creative_recommendations_json']:
        if not all(creative.get(x) for x in ('element', 'proposed_change', 'reference')):
            errors.append('Creative recommendation lacks element, change or precise reference')
        aid = creative.get('ad_variant_id')
        if aid is not None and aid not in corpus.ads:
            errors.append('Unknown creative ad')
        if aid in corpus.ads and corpus.ads[aid]['media_path'] and inspected is not None and aid not in inspected:
            errors.append('Creative media claim requires inspect_creative: ' + aid)
    return sorted(set(errors))
