"""Arithmetic helpers; the model selects comparable evidence and signed terms."""
import datetime as dt
import math
from collections import defaultdict
from .bounds import apply_bounds
from .inputs import request_amount, request_date


def allocate(corpus, request, evidence, candidates):
    """Rank selected candidates and fill budget subject to verified constraints."""
    scopes = {s['scope_id']: s for s in evidence['scopes']}
    deliveries = {d['delivery_id']: d for d in evidence['deliveries']}
    limits = {(l['scope_id'], l['ad_id']): l for l in evidence['ad_limits']}
    ranked, excluded, seen = [], [], set()
    for candidate in candidates:
        ids = candidate['delivery_ids']
        if not ids or any(i not in deliveries for i in ids):
            raise ValueError('Candidates need retrieved deliveries')
        keys = {(deliveries[i]['scope_id'], deliveries[i]['ad_id']) for i in ids}
        if len(keys) != 1:
            raise ValueError('One candidate must be one ad and scope')
        key = next(iter(keys))
        if key in seen:
            raise ValueError('Duplicate candidate pair')
        seen.add(key)
        sid, aid = key
        m = corpus.metrics(request, ids, outcome_report_ids=candidate.get('outcome_report_ids'),
                           secondary_report_ids=candidate.get('secondary_report_ids'))
        if candidate.get('secondary_bounds'):
            m['secondary'] = apply_bounds(request, m['secondary'], candidate['secondary_bounds'])
        reason = None
        if scopes.get(sid, {}).get('eligible') != 1 or corpus.ads[aid]['ad_source'] != 'campaign' or corpus.ads[aid]['campaign_id'] != request['campaign_id']:
            reason = 'Not an eligible campaign placement'
        elif m['primary']['status'] not in ('confirmed', 'unavailable') or not m['qualifying_outcomes'] or m['spend_usd'] <= 0 or m['secondary']['meets_limit'] is not True:
            reason = 'No mature positive outcomes and passing secondary'
        if reason:
            excluded.append({'ad_variant_id': aid, 'scope_id': sid, 'reason': reason})
            continue
        yield_per_dollar = m['qualifying_outcomes'] / m['spend_usd']
        if request['objective'] == 'net_value':
            contribution = candidate.get('contribution_per_outcome_usd')
            if not isinstance(contribution, (int,float)) or not math.isfinite(contribution):
                raise ValueError('net_value requires a signed contribution per outcome')
            score = yield_per_dollar * contribution - 1
            if score <= 0:
                excluded.append({'ad_variant_id': aid, 'scope_id': sid, 'reason': 'Nonpositive expected incremental contribution'})
                continue
        else:
            score = yield_per_dollar
        cap = request_amount(request, 'budget_usd')
        limit = limits.get(key)
        if limit:
            if limit['max_spend_usd'] is not None:
                cap = min(cap, limit['max_spend_usd'])
            if limit['remaining_capacity'] is not None:
                cap = min(cap, limit['remaining_capacity'] / yield_per_dollar)
        ranked.append((score, sid, aid, cap, yield_per_dollar))
    remaining = request_amount(request, 'budget_usd')
    allocated, scope_spent = [], defaultdict(float)
    for score, sid, aid, cap, yield_per_dollar in sorted(ranked, reverse=True):
        scope_cap = scopes[sid]['max_spend_usd']
        room = remaining if scope_cap is None else max(0, scope_cap - scope_spent[sid])
        # Floor cents so rounding never violates a physical capacity.
        amount = math.floor((min(remaining, room, cap) + 1e-9) * 100) / 100
        if amount <= 0:
            continue
        allocated.append({'ad_variant_id': aid, 'scope': {'scope_id': sid}, 'allocation_usd': amount,
                          'projected_outcomes': amount * yield_per_dollar, 'ranking_score_per_dollar': score})
        scope_spent[sid] += amount
        remaining = round(remaining - amount, 2)
    return {'allocations': allocated, 'unallocated_budget_usd': remaining, 'excluded': excluded,
            'assumptions': 'Constant marginal yield at observed rates within supplied caps. Model must exclude candidates violating request-specific sample, population or economic conditions; projections are not confirmed results.'}


def test_feasibility(request, arm_media_usd, one_time_fees_usd, rollout_allocation_usd,
                     delivery_days, reporting_days, result_deadline=None, start_date=None):
    """Check whether test costs and reporting delays fit the proposal."""
    numbers = arm_media_usd + [one_time_fees_usd, rollout_allocation_usd, delivery_days, reporting_days]
    if len(arm_media_usd) < 2 or any(not isinstance(n, (int,float)) or not math.isfinite(n) or n < 0 for n in numbers):
        raise ValueError('Need two nonnegative arms and finite, nonnegative costs/times')
    if delivery_days != int(delivery_days) or reporting_days != int(reporting_days):
        raise ValueError('Timing must use whole calendar days')
    available = round(request_amount(request, 'budget_usd') - rollout_allocation_usd, 2)
    if available < 0:
        raise ValueError('Rollout exceeds budget')
    cost = round(sum(arm_media_usd) + one_time_fees_usd, 2)
    start = dt.date.fromisoformat(start_date or request['as_of'])
    if start < request_date(request, 'as_of'):
        raise ValueError('Future test cannot start before the decision cutoff')
    ready = start + dt.timedelta(days=delivery_days + reporting_days)
    result = {'estimated_cost_usd': cost, 'arm_media_usd': arm_media_usd,
              'one_time_fees_usd': one_time_fees_usd, 'available_for_test_usd': available,
              'fits_budget': cost <= available, 'start_date': start.isoformat(),
              'delivery_days': delivery_days, 'reporting_days': reporting_days,
              'result_available_on': ready.isoformat()}
    if result_deadline is not None:
        result.update(result_deadline=result_deadline,
                      fits_deadline=ready <= dt.date.fromisoformat(result_deadline))
    return result


def project_value(corpus, request, delivery_ids, reservation_spend_usd,
                  gross_contribution_per_outcome_usd, incentive_cost_usd=0, round_down=True,
                  outcome_report_ids=None, secondary_report_ids=None):
    """Estimate net value for a discrete reservation from settled evidence."""
    values = (reservation_spend_usd, gross_contribution_per_outcome_usd, incentive_cost_usd)
    if any(not isinstance(n, (int,float)) or not math.isfinite(n) for n in values) or reservation_spend_usd < 0 or incentive_cost_usd < 0:
        raise ValueError('Invalid projection economic terms')
    historical = corpus.metrics(request, delivery_ids, outcome_report_ids=outcome_report_ids,
                                secondary_report_ids=secondary_report_ids)
    count, spend = historical['qualifying_outcomes'], historical['spend_usd']
    if count is None or spend <= 0:
        raise ValueError('Projection requires settled outcomes and positive observed spend')
    forecast = reservation_spend_usd * count / spend
    forecast = math.floor(forecast + 1e-10) if round_down else forecast
    contribution = gross_contribution_per_outcome_usd - incentive_cost_usd
    return {'name': 'net_value', 'unit': 'USD', 'status': 'projected',
            'value': forecast * contribution - reservation_spend_usd,
            'forecast_spend_usd': reservation_spend_usd, 'projected_outcomes': forecast,
            'round_down': round_down, 'gross_contribution_per_outcome_usd': gross_contribution_per_outcome_usd,
            'incentive_cost_usd': incentive_cost_usd, 'contribution_per_outcome_usd': contribution,
            'economic_formula': 'projected_outcomes * (gross_contribution_per_outcome_usd - incentive_cost_usd) - forecast_spend_usd'}
