#!/usr/bin/env python3
"""Evaluate actual output against independent tools and generation traces."""
import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_agent.data import Corpus
from campaign_agent.validation import FIELDS, JSON_FIELDS, validate


def main():
    """Evaluate saved decisions and publish case verdicts and usage reports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', default='dataset')
    parser.add_argument('--requests', default='marketing_requests.csv')
    parser.add_argument('--output', default='output.csv')
    parser.add_argument('--traces', default=str(Path(__file__).resolve().parents[1] / 'traces'))
    parser.add_argument('--reports', default=str(Path(__file__).parent))
    args = parser.parse_args()
    corpus = Corpus(args.dataset)
    requests = corpus.requests(args.requests)
    with open(args.output, newline='', encoding='utf-8') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            raise ValueError('CSV header does not match contract')
        rows = list(reader)
    ids = [r['case_id'] for r in rows]
    if len(set(ids)) != len(ids) or set(ids) != {r['case_id'] for r in requests}:
        raise ValueError('CSV case coverage mismatch or duplicate IDs')
    by_id = {r['case_id']: r for r in rows}
    verdicts = []
    usage = defaultdict(lambda: {'calls': 0, 'input': 0, 'output': 0})
    fingerprint = corpus.fingerprint()
    for request in requests:
        plan = dict(by_id[request['case_id']])
        for field in JSON_FIELDS:
            plan[field] = json.loads(plan[field])
        plan['unallocated_budget_usd'] = float(plan['unallocated_budget_usd'])
        errors = []
        path = Path(args.traces) / (request['case_id'] + '.json')
        trace = json.loads(path.read_text()) if path.is_file() else {}
        if not trace or trace.get('status') != 'complete':
            errors.append('No complete agent trace')
        if trace.get('dataset_fingerprint') != fingerprint:
            errors.append('Dataset fingerprint mismatch')
        if trace.get('request_hash') != hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest():
            errors.append('Request hash mismatch')
        if trace.get('plan') != plan:
            errors.append('CSV differs from traced agent result')
        evidence = corpus.evidence(request)
        if trace.get('evidence') != evidence:
            errors.append('Trace retrieval differs from independent evidence reconstruction')
        errors += validate(corpus, request, evidence, plan, trace.get('media_inspections', {}))
        judge = trace.get('judge', {})
        if judge.get('verdict') != 'pass':
            errors.append('Semantic reviewer verdict is not pass: ' + str(judge.get('verdict', 'missing')))
            errors += ['Semantic reviewer: ' + str(x) for x in judge.get('reasons', ['missing review'])]
        verdict = 'FAIL' if errors else 'PASS'
        verdicts.append((request['case_id'], verdict, errors))
        for call in trace.get('model_calls', []):
            key = (call['provider'], call['model'])
            usage[key]['calls'] += 1
            usage[key]['input'] += call.get('usage', {}).get('prompt_tokens', 0)
            usage[key]['output'] += call.get('usage', {}).get('completion_tokens', 0)
    reports = Path(args.reports)
    reports.mkdir(parents=True, exist_ok=True)
    content = ['# Full-run evaluation', '', f'Dataset fingerprint: `{fingerprint}`', '',
               'Checks: reconstructed retrieval; cutoff; CSV-to-trace equality; metric arithmetic and provenance; eligibility; ad/scope/capacity caps; budget; completed comparison coverage; creative inspection; independent model review.', '',
               'The semantic reviewer is fallible. PASS is this workflow\'s verdict, not an official score.', '',
               f'{sum(v == "PASS" for _,v,_ in verdicts)} / {len(verdicts)} passed.', '', '| Case | Verdict | Reasons |', '|---|---|---|']
    for case, verdict, errors in verdicts:
        reason = '; '.join(errors).replace('|', '/').replace('\n', ' ') if errors else 'Numeric, retrieval, decision checks and semantic review passed.'
        content.append(f'| {case} | {verdict} | {reason} |')
    (reports / 'evaluation.md').write_text('\n'.join(content) + '\n')
    # User-supplied prices per million tokens take precedence. Unknown model prices
    # stay unknown; never report fabricated zero cost for an unrecognized model.
    import os
    prices = json.loads(os.getenv('MODEL_PRICES_JSON', '{"gpt-4.1":[2,8],"gpt-4.1-mini":[0.4,1.6],"gpt-5.4-mini":[0.75,4.5]}'))
    usage_lines = ['# Full-run token usage and estimated cost', '',
                   f'Requests: {len(requests)}. Counts include planning, vision, repair and semantic review calls retained in these final traces.', '',
                   'Prices are USD per million tokens, configurable with MODEL_PRICES_JSON. Default model prices are estimates; verify current provider pricing. Cached-token discounts are ignored. Development-chat tokens, API probes, and superseded experimental attempts outside the retained final traces are excluded; this is not an account billing statement.', '',
                   '| Provider / model | Calls | Input | Output | Estimated USD |', '|---|---:|---:|---:|---:|']
    total_cost, known = 0, True
    for (provider, model), counts in sorted(usage.items()):
        name = next((n for n in sorted(prices, key=len, reverse=True) if model == n or model.startswith(n + '-')), None)
        cost = (counts['input'] * prices[name][0] + counts['output'] * prices[name][1]) / 1e6 if name and provider == 'OpenAI' else None
        known &= cost is not None
        total_cost += cost or 0
        usage_lines.append(f'| {provider} / {model} | {counts["calls"]} | {counts["input"]} | {counts["output"]} | {cost if cost is not None else "unknown"} |')
    tokens = sum(c['input'] + c['output'] for c in usage.values())
    usage_lines += ['', f'Total tokens: {tokens}. Average tokens/request: {tokens/len(requests):.2f}.',
                    f'Estimated total cost: {total_cost:.6f} USD; per request: {total_cost/len(requests):.6f} USD.' if known else 'Overall cost is unknown because at least one model lacks configured pricing.']
    (reports / 'usage_report.md').write_text('\n'.join(usage_lines) + '\n')
    print(f'Evaluated {len(verdicts)} cases; {sum(v == "FAIL" for _,v,_ in verdicts)} failed.')
    return int(any(v == 'FAIL' for _,v,_ in verdicts))


if __name__ == '__main__':
    raise SystemExit(main())
