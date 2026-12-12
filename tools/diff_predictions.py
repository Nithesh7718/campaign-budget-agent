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
        decision_changed = any(key in changed for key in ('allocations_json', 'unallocated_budget_usd'))
        known_fallback = new['rationale'].startswith('UNCERTAINTY [')
        cases[case] = {
            'changed_fields': changed,
            'allocation_or_remainder_changed': decision_changed,
            'explanation': ('The new plan reports a fallback and holds spending for review.'
                            if known_fallback else
                            'The new recommendation cites the rationale below. Attribution to a specific code change is unverified.'),
            'new_rationale': new['rationale'],
        }
    return {'field_counts': dict(counts), 'changed_cases': len(cases),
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
