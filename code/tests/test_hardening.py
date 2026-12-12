"""Exercise the input and model boundaries without network access."""
import csv
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_agent.inputs import amount, media_paths, parse_request


class HardeningTests(unittest.TestCase):
    def test_input_boundary(self):
        """Reject malformed IDs, dates, amounts and paths before tool execution."""
        row = dict(case_id='case_10', campaign_id='campaign_1', question='test',
                   as_of='2026-01-01', decision_deadline='2026-01-02', budget_usd='10.50',
                   secondary_limit_pct='50', secondary_operator='<=', outcome_value_usd='',
                   incentive_cost_usd='', success_event='sale', secondary_metric='chargeback',
                   objective='cost_per_outcome')
        self.assertEqual(parse_request(row).wire, row)
        for field, value in [('case_id', '../bad'), ('as_of','2026-02-30'), ('budget_usd','NaN'), ('secondary_limit_pct','101')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                parse_request(dict(row, **{field:value}))
        self.assertIsNone(amount('', 'optional', True))
        with self.assertRaises(ValueError):
            media_paths(Path.cwd(), '../outside.jpg')

    def test_schema_rejects_invalid_labels_and_types(self):
        """Route invalid model fields to repair before semantic validation."""
        from test_evidence import fixture
        from campaign_agent.schema import check_plan
        _, _, _, plan = fixture()
        self.assertEqual(check_plan(plan), [])
        plan['decision_metrics_json'][0]['primary']['status'] = 'certain'
        plan['allocations_json'][0]['allocation_usd'] = True
        self.assertEqual(len(check_plan(plan)), 2)
