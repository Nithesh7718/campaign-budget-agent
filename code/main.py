#!/usr/bin/env python3
"""Run: python3 code/main.py --dataset dataset --output output.csv"""
import argparse
import csv
import hashlib
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from campaign_agent.agent import run_case
from campaign_agent.data import Corpus
from campaign_agent.inputs import media_paths
from campaign_agent.model import OpenAI
from campaign_agent.validation import FIELDS, JSON_FIELDS, validate


def main():
    """Run the selected requests or inspect their inputs before generation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', default='dataset')
    parser.add_argument('--requests', default='marketing_requests.csv')
    parser.add_argument('--output', default='output.csv')
    parser.add_argument('--traces', default=str(Path(__file__).parent / 'traces'))
    parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--rerun-case', action='append', default=[], help='Regenerate a reviewed case through the agent even if cached; repeatable')
    parser.add_argument('--preflight', action='store_true')
    args = parser.parse_args()
    corpus = Corpus(args.dataset)
    requests = corpus.requests(args.requests)
    if args.limit is not None:
        requests = requests[:args.limit]
    fingerprint = corpus.fingerprint()
    if args.preflight:
        missing = sorted({str(p.relative_to(corpus.root)) for a in corpus.ads.values()
                          for p in media_paths(corpus.root, a['media_path']) if not p.is_file()})
        for request in requests:
            corpus.evidence(request)
        print(json.dumps({'requests': len(requests), 'fingerprint': fingerprint,
                          'missing_media': missing, 'openai_key_configured': bool(os.getenv('OPENAI_API_KEY'))}, indent=2))
        return 1 if missing else 0
    # Fail before creating partial predictions if credentials are unavailable.
    try:
        OpenAI()
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    traces = Path(args.traces)
    traces.mkdir(parents=True, exist_ok=True)
    results = {}
    failures = []
    fallbacks = []

    def process(request):
        """Produce or reuse one request trace for the concurrent runner."""
        path = traces / (request['case_id'] + '.json')
        previous_review = None
        request_hash = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
        if args.resume and path.is_file() and request['case_id'] not in args.rerun_case:
            saved = json.loads(path.read_text())
            if saved.get('judge', {}).get('verdict') != 'pass':
                previous_review = saved.get('judge')
            if saved.get('dataset_fingerprint') == fingerprint and saved.get('request_hash') == request_hash and saved.get('status') == 'complete' and saved.get('judge', {}).get('verdict') == 'pass':
                if not validate(corpus, request, corpus.evidence(request), saved['plan'], saved.get('media_inspections', {})):
                    return saved
        client = OpenAI()
        current = {}
        def checkpoint(value):
            """Persist an in-progress trace atomically so a stopped run can be inspected."""
            current.clear()
            current.update(value)
            current.update(dataset_fingerprint=fingerprint, request_hash=request_hash)
            temp = path.with_suffix('.tmp')
            temp.write_text(json.dumps(current, ensure_ascii=False, indent=2) + '\n')
            temp.replace(path)
        try:
            trace = run_case(corpus, request, client, on_progress=checkpoint, review_feedback=previous_review)
        except Exception as exc:
            trace = dict(current)
            trace.update(case_id=request['case_id'], status='failed', error=str(exc), model_calls=client.calls)
        trace.update(dataset_fingerprint=fingerprint, request_hash=request_hash)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + '\n')
        temp.replace(path)
        return trace

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(process, r): r['case_id'] for r in requests}
        for future in as_completed(futures):
            trace = future.result()
            if trace['status'] == 'complete':
                results[trace['case_id']] = trace['plan']
            elif trace['status'] == 'fallback':
                results[trace['case_id']] = trace['plan']
                fallbacks.append(trace['case_id'])
            else:
                failures.append(trace['case_id'])
                print('FAILED ' + trace['case_id'] + ': ' + trace.get('error', 'tool budget exhausted'), file=sys.stderr, flush=True)
    if failures:
        print(f'No CSV written: {len(failures)} cases failed. Fix and rerun with --resume.', file=sys.stderr)
        return 1
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix('.tmp')
    with temp.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        for request in requests:
            plan = results[request['case_id']]
            row = {key: plan[key] for key in FIELDS}
            for key in JSON_FIELDS:
                row[key] = json.dumps(row[key], ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            writer.writerow(row)
    temp.replace(output)
    print(f'Wrote {len(results)} plans to {output}')
    if fallbacks:
        print(f'Human review required for {len(fallbacks)} fallback rows.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
