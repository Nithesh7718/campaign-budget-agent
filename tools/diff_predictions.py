#!/usr/bin/env python3
"""Compare two generated CSVs by case and field without modifying either run."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


def load(path):
    """Decode CSV cells so formatting changes do not count as semantic differences."""
    with path.open(encoding='utf-8', newline='') as handle:
        decoded = {}
        for row in csv.DictReader(handle):
            case = row['case_id']
            if case in decoded:
                raise ValueError(f'Duplicate case_id {case}')
            decoded[case] = {
                k: json.loads(v) if k.endswith('_json') else
                float(v) if k == 'unallocated_budget_usd' else v
                for k, v in row.items()
            }
        return decoded


def allocations_by_placement(row):
    """Combine repeated amounts by ad and scope so list order has no effect."""
    amounts = Counter()
    for item in row['allocations_json']:
        placement = (item['scope']['scope_id'], item['ad_variant_id'])
        amounts[placement] += item['allocation_usd']
    return amounts


def explain(old, new, changed):
    """Describe material field changes from observable old and new values."""
    explanations = []
    old_spend = allocations_by_placement(old)
    new_spend = allocations_by_placement(new)
    for scope, ad in sorted(old_spend.keys() | new_spend.keys()):
        if old_spend[scope, ad] != new_spend[scope, ad]:
            explanations.append(
                f'{scope} / {ad} spending changed from ${old_spend[scope, ad]:.2f} '
                f'to ${new_spend[scope, ad]:.2f}.')
    if old['unallocated_budget_usd'] != new['unallocated_budget_usd']:
        explanations.append(
            f'Budget held changed from ${old["unallocated_budget_usd"]:.2f} '
            f'to ${new["unallocated_budget_usd"]:.2f}.')
    for key, description in (
        ('decision_metrics_json', 'Decision metrics or their supporting records changed.'),
        ('creative_recommendations_json', 'Creative recommendations or their references changed.'),
        ('comparisons_json', 'Comparison claims, test designs or feasibility details changed.'),
        ('evidence_refs_json', 'Citations or citation details changed.'),
    ):
        if key in changed:
            explanations.append(description)
    if new['rationale'].startswith('UNCERTAINTY ['):
        explanations.append('The new plan reports a fallback and holds all spending for review.')
    elif old_spend != new_spend:
        explanations.append('The new rationale gives the model’s stated justification. Causation by a particular code change is unverified.')
    return explanations


def compare(before, after):
    """Collect changed columns and identify allocation decisions needing review."""
    counts = Counter()
    cases = {}
    for case in sorted(before.keys() & after.keys()):
        old, new = before[case], after[case]
        changed = {key: {'before': old[key], 'after': new[key]}
                   for key in old if old[key] != new[key]}
        if not changed:
            continue
        counts.update(changed.keys())
        decision_changed = (allocations_by_placement(old) != allocations_by_placement(new)
                            or old['unallocated_budget_usd'] != new['unallocated_budget_usd'])
        cases[case] = {
            'changed_fields': changed,
            'allocation_or_remainder_changed': decision_changed,
            'explanations': explain(old, new, changed),
            'old_rationale': old['rationale'],
            'new_rationale': new['rationale'],
        }
    return {'field_counts': dict(counts), 'changed_cases': len(cases),
            'allocation_or_remainder_changes': sum(row['allocation_or_remainder_changed'] for row in cases.values()),
            'only_before': sorted(before.keys() - after.keys()),
            'only_after': sorted(after.keys() - before.keys()), 'cases': cases}


def main():
    """Write a local review file with old and new values for every field change."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = compare(load(args.before), load(args.after))
    args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({key: value for key, value in report.items() if key != 'cases'}, indent=2))


if __name__ == '__main__':
    main()
