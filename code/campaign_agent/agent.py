import json
import subprocess
from .inputs import request_amount
from . import media
from .prompts import SYSTEM, JUDGE
from .validation import validate
from .planning import allocate, test_feasibility, project_value
from .render import render
from .bounds import apply_bounds


def tool(name, description, properties, required):
    """Describe an agent function for either supported OpenAI endpoint."""
    return {'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}}}


TOOLS = [
    tool('calculate_secondary_bounds', 'Use ONLY when the request authorizes a fixed cohort and one event at most per unresolved record. Compute best/worst rates and prove the limit without pretending the pending rate is confirmed. Supply exact request quotes for authorization, cohort and observed count.',
         {'delivery_ids': {'type': 'array', 'items': {'type': 'string'}}, 'bounds': {'type': 'object'}}, ['delivery_ids', 'bounds']),
    tool('finalize_plan', 'Submit your complete decision draft. This tool renders exact source metrics, budget accounting and missing record citations, then independently validates. It never changes your funding, comparison or creative decisions. A valid draft proceeds directly to semantic review.',
         {'plan': {'type': 'object'}}, ['plan']),
    tool('project_reservation_value', 'Project reservation economics from settled historical outcomes. Use signed gross contribution and subtract incentive once; floor whole outcomes when required.',
         {'delivery_ids': {'type': 'array', 'items': {'type': 'string'}}, 'reservation_spend_usd': {'type': 'number'},
          'gross_contribution_per_outcome_usd': {'type': 'number'}, 'incentive_cost_usd': {'type': 'number'}, 'round_down': {'type': 'boolean'},
          'outcome_report_ids': {'type': 'array', 'items': {'type': 'string'}}, 'secondary_report_ids': {'type': 'array', 'items': {'type': 'string'}}},
         ['delivery_ids', 'reservation_spend_usd', 'gross_contribution_per_outcome_usd']),
    tool('allocate_supported_budget', 'Rank model-selected comparable candidates and allocate within budget/scope/ad/capacity limits. Exclude request-specific unproven candidates yourself.',
         {'candidates': {'type': 'array', 'items': {'type': 'object', 'properties': {'delivery_ids': {'type': 'array', 'items': {'type': 'string'}}, 'contribution_per_outcome_usd': {'type': 'number'},
          'outcome_report_ids': {'type': 'array', 'items': {'type': 'string'}}, 'secondary_report_ids': {'type': 'array', 'items': {'type': 'string'}},
          'secondary_bounds': {'type': 'object'}}, 'required': ['delivery_ids']}}}, ['candidates']),
    tool('calculate_test_feasibility', 'Sum BOTH test arms and fees, compare to post-rollout budget, add delivery and reporting calendar days. Include result_deadline only if the request specifies one.',
         {'arm_media_usd': {'type': 'array', 'items': {'type': 'number'}}, 'one_time_fees_usd': {'type': 'number'},
          'rollout_allocation_usd': {'type': 'number'}, 'delivery_days': {'type': 'integer'},
          'reporting_days': {'type': 'integer'}, 'result_deadline': {'type': 'string'}, 'start_date': {'type': 'string'}},
         ['arm_media_usd', 'one_time_fees_usd', 'rollout_allocation_usd', 'delivery_days', 'reporting_days']),
    tool('calculate_metrics', 'Calculate exact metrics for explicitly selected comparable deliveries. Latest visible snapshots only.',
         {'delivery_ids': {'type': 'array', 'items': {'type': 'string'}}, 'outcome_event': {'type': 'string'},
          'contribution_per_outcome_usd': {'type': 'number'},
          'outcome_report_ids': {'type': 'array', 'items': {'type': 'string'}},
          'secondary_report_ids': {'type': 'array', 'items': {'type': 'string'}}}, ['delivery_ids']),
    tool('inspect_creative', 'Read local image or video using vision. Optional ORIGINAL video window bounds in milliseconds.',
         {'ad_id': {'type': 'string'}, 'start_ms': {'type': 'integer', 'minimum': 0}, 'end_ms': {'type': 'integer', 'minimum': 1}}, ['ad_id']),
    tool('validate_plan', 'Independently verify candidate plan schema, evidence, metrics, constraints and accounting.',
         {'plan': {'type': 'object'}}, ['plan'])
]


def flag_uncertainty(plan, evidence, events):
    """Attach explicit evidence caveats without changing approved allocations."""
    flags = []
    metrics = plan['decision_metrics_json']
    if not metrics or not evidence['deliveries']:
        flags.append('thin_evidence')
    if any(metric[part]['status'] in ('pending', 'unavailable', 'partial_window')
           for metric in metrics for part in ('primary', 'secondary')):
        flags.append('missing_or_incomplete_measurement')
    if any(metric['secondary'].get('authorization_basis') == 'fixed_cohort_bound'
           for metric in metrics):
        flags.append('bound_authorization_requires_human_review')
    analyzed = {item['comparison_id'] for item in plan['comparisons_json']
                if item['status'] == 'analyzed'}
    expected = {item['comparison_id'] for item in evidence['comparisons']}
    if expected - analyzed:
        flags.append('unsupported_comparison')
    if any(event.get('name') == 'inspect_creative' and 'error' in event['result']
           for event in events):
        flags.append('media_inspection_failed')
    if flags:
        plan['rationale'] += ' UNCERTAINTY [' + ', '.join(flags) + '].'
    return flags


def run_case(corpus, request, client, max_steps=18, on_progress=None, review_feedback=None):
    """Collect evidence, obtain a plan and steer invalid drafts through bounded review."""
    evidence = corpus.evidence(request)
    inspected, events, metric_selections, bound_selections = {}, [], {}, {}
    start_calls = len(client.calls)
    messages = [{'role': 'system', 'content': SYSTEM},
                {'role': 'user', 'content': json.dumps(evidence, ensure_ascii=False)}]
    if review_feedback:
        messages.append({'role': 'user', 'content': 'A previous independent review raised these concerns. Recheck the source evidence and correct the decision; do not blindly repeat the previous plan: ' + json.dumps(review_feedback)})
    plan, judge, semantic_repairs = None, None, 0
    def checkpoint():
        """Expose a partial trace so callers can persist progress."""
        if on_progress:
            on_progress({'trace_version': 1, 'case_id': request['case_id'], 'status': 'running', 'evidence': evidence,
                         'events': events, 'media_inspections': inspected,
                         'system_prompt': SYSTEM, 'judge_prompt': JUDGE,
                         'prior_review_feedback': review_feedback,
                         'model_calls': client.calls[start_calls:]})
    allowed_deliveries = {d['delivery_id'] for d in evidence['deliveries']}
    allowed_ads = {a['ad_id'] for a in evidence['ads']}
    for _ in range(max_steps):
        finalized = None
        message = client.complete(messages, tools=TOOLS, json_mode=True)
        messages.append(message)
        events.append({'kind': 'assistant', 'message': message})
        checkpoint()
        if message.get('tool_calls'):
            for call in message['tool_calls']:
                name = call['function']['name']
                try:
                    args = json.loads(call['function']['arguments'])
                    if name == 'finalize_plan':
                        for metric in args['plan'].get('decision_metrics_json', []):
                            selection = metric_selections.get(tuple(sorted(metric.get('delivery_ids', []))), {})
                            for field, value in selection.items():
                                metric.setdefault(field, value)
                            bounds = bound_selections.get(tuple(sorted(metric.get('delivery_ids', []))))
                            if bounds:
                                metric.setdefault('secondary', {}).setdefault('bounds', bounds)
                        candidate = render(corpus, request, evidence, args['plan'])
                        issues = validate(corpus, request, evidence, candidate, inspected)
                        result = {'plan': candidate, 'errors': issues}
                        if not issues:
                            finalized = candidate
                    elif name == 'calculate_secondary_bounds':
                        if not set(args['delivery_ids']).issubset(allowed_deliveries):
                            raise ValueError('Unretrieved deliveries')
                        selection = metric_selections.get(tuple(sorted(args['delivery_ids'])), {})
                        actual = corpus.metrics(request, args['delivery_ids'], **selection)
                        result = apply_bounds(request, actual['secondary'], args['bounds'])
                        bound_selections[tuple(sorted(args['delivery_ids']))] = result['bounds']
                    elif name == 'project_reservation_value':
                        if not set(args['delivery_ids']).issubset(allowed_deliveries):
                            raise ValueError('Unretrieved delivery IDs')
                        result = project_value(corpus, request, **args)
                    elif name == 'allocate_supported_budget':
                        for candidate in args['candidates']:
                            key = tuple(sorted(candidate['delivery_ids']))
                            for field, value in metric_selections.get(key, {}).items():
                                candidate.setdefault(field, value)
                            if key in bound_selections:
                                candidate.setdefault('secondary_bounds', bound_selections[key])
                        result = allocate(corpus, request, evidence, **args)
                    elif name == 'calculate_test_feasibility':
                        result = test_feasibility(request, **args)
                    elif name == 'calculate_metrics':
                        if not set(args['delivery_ids']).issubset(allowed_deliveries):
                            raise ValueError('Unretrieved delivery IDs')
                        result = corpus.metrics(request, **args)
                        metric_selections[tuple(sorted(args['delivery_ids']))] = {
                            field: args[field] for field in ('outcome_report_ids', 'secondary_report_ids') if field in args}
                    elif name == 'inspect_creative':
                        if args['ad_id'] not in allowed_ads:
                            raise ValueError('Unretrieved ad')
                        result = media.inspect(corpus, client, **args)
                        inspected.setdefault(args['ad_id'], []).append(result)
                    elif name == 'validate_plan':
                        result = {'errors': validate(corpus, request, evidence, args['plan'], inspected)}
                    else:
                        raise ValueError('Unknown tool')
                except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as exc:
                    result = {'error': str(exc)}
                events.append({'kind': 'tool', 'name': name, 'arguments': call['function']['arguments'], 'result': result})
                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(result, ensure_ascii=False)})
                checkpoint()
            if finalized is None:
                continue
            candidate, errors = finalized, []
        else:
            try:
                candidate = json.loads(message.get('content') or '')
                errors = validate(corpus, request, evidence, candidate, inspected)
            except (ValueError, TypeError) as exc:
                errors = ['Return a single JSON object: ' + str(exc)]
        events.append({'kind': 'verifier_result', 'errors': errors})
        if errors:
            messages.append({'role': 'user', 'content': 'Repair the plan. Independent validation errors: ' + json.dumps(errors)})
            events.append({'kind': 'validation', 'errors': errors})
            checkpoint()
            continue
        judge_message = client.complete([{'role': 'system', 'content': JUDGE},
            {'role': 'user', 'content': json.dumps({'evidence': evidence, 'plan': candidate,
                'media_inspections': inspected, 'tool_events': [e for e in events if e['kind'] == 'tool' and e['name'] not in ('validate_plan', 'finalize_plan')],
                'final_numeric_validation': 'passed; prior invalid drafts were repaired'}, ensure_ascii=False)}],
            model=client.judge_model, json_mode=True, purpose='judge')
        try:
            judge = json.loads(judge_message['content'] or '')
            if not isinstance(judge, dict) or judge.get('verdict') not in ('pass', 'fail', 'review'):
                raise ValueError('Unexpected reviewer verdict')
        except (ValueError, TypeError):
            judge = {'verdict': 'review', 'reasons': ['Invalid reviewer output']}
        plan = candidate
        events.append({'kind': 'semantic_review', 'result': judge})
        checkpoint()
        if judge.get('verdict') != 'pass' and semantic_repairs < 2:
            semantic_repairs += 1
            messages.append({'role': 'user', 'content': 'Independent semantic review found concerns. Revisit the evidence and repair the plan, or explain with citations why the concern is inapplicable: ' + json.dumps(judge)})
            continue
        break
    trace = {'trace_version': 1, 'case_id': request['case_id'], 'evidence': evidence, 'events': events,
             'media_inspections': inspected, 'plan': plan,
             'system_prompt': SYSTEM, 'judge_prompt': JUDGE,
             'prior_review_feedback': review_feedback,
             'model_calls': client.calls[start_calls:]}
    if plan is None or judge.get('verdict') != 'pass':
        reason = ('invalid_model_plan' if plan is None else 'review_unresolved')
        trace.update(status='fallback', uncertainty=[reason],
                     plan={'case_id': request['case_id'], 'allocations_json': [],
                           'unallocated_budget_usd': request_amount(request, 'budget_usd'),
                           'decision_metrics_json': [], 'creative_recommendations_json': [],
                           'comparisons_json': [],
                           'evidence_refs_json': [{'source_id': request['case_id'],
                                                   'detail': 'Request budget held for review.'}],
                           'rationale': f'UNCERTAINTY [{reason}] Spend held for human review.'})
        trace['uncertainty'].extend(flag_uncertainty(trace['plan'], evidence, events))
        if any('quote' in str(event.get('result', {})).lower()
               for event in events if event.get('name') == 'calculate_secondary_bounds'):
            trace['uncertainty'].append('bound_authorization_requires_human_review')
            trace['plan']['rationale'] += ' UNCERTAINTY [bound_authorization_requires_human_review].'
        trace['judge'] = {'verdict': 'review', 'reasons': [reason]}
        return trace
    trace['uncertainty'] = flag_uncertainty(plan, evidence, events)
    trace['judge'] = judge
    trace['model_calls'] = client.calls[start_calls:]
    trace['status'] = 'complete'
    return trace
