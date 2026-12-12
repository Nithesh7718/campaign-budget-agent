"""Exercise the input and model boundaries without network access."""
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

    def test_creative_reference_accepts_legacy_object(self):
        """Accept the retained object-shaped reference without weakening required content."""
        from test_evidence import fixture
        from campaign_agent.schema import check_plan
        _, _, _, plan = fixture()
        plan['creative_recommendations_json'] = [{
            'ad_variant_id': None,
            'element': 'opening frame',
            'proposed_change': 'Keep the product visible',
            'reference': {'timestamp': '00:03-00:04', 'detail': 'Product close-up'},
        }]
        self.assertEqual(check_plan(plan), [])
        plan['creative_recommendations_json'][0]['reference'] = {}
        self.assertIn('Invalid creative text or reference field', check_plan(plan))

    def test_invalid_plan_exhaustion_holds_budget(self):
        """Keep a failed draft visible and preserve the entire budget."""
        from test_evidence import fixture
        from campaign_agent.agent import run_case
        corpus, request, evidence, _ = fixture()
        corpus.evidence = lambda request: evidence

        class Stub:
            calls = []

            def complete(self, *args, **kwargs):
                """Return an invalid proposal on every attempt."""
                return {'role': 'assistant', 'content': '{}'}

        trace = run_case(corpus, request, Stub(), max_steps=2)
        self.assertEqual(trace['status'], 'fallback')
        self.assertEqual(trace['plan']['allocations_json'], [])
        self.assertEqual(trace['plan']['unallocated_budget_usd'], 100)
        self.assertIn('invalid_model_plan', trace['plan']['rationale'])
        self.assertEqual(sum(e['kind']=='verifier_result' for e in trace['events']), 2)

    def test_transport_backoff_is_bounded(self):
        """Check the retry schedule when transient HTTP failures persist."""
        import io
        from unittest.mock import patch
        from urllib.error import HTTPError
        from campaign_agent.model import OpenAI
        failure = HTTPError('https://example.invalid', 503, 'unavailable', {},
                            io.BytesIO(b'{}'))
        clock = [0.0]

        def advance(seconds):
            """Advance an offline clock without sleeping."""
            clock[0] += seconds

        with patch.dict('os.environ', {'OPENAI_API_KEY': 'offline-fixture'}), \
             patch('urllib.request.urlopen', side_effect=failure) as endpoint, \
             patch('campaign_agent.model.RateLimiter.acquire'), \
             patch('campaign_agent.model.time.sleep', side_effect=advance) as sleep, \
             patch('campaign_agent.model.time.monotonic', side_effect=lambda: clock[0]):
            with self.assertRaisesRegex(RuntimeError, 'HTTP 503'):
                OpenAI().complete([{'role': 'user', 'content': 'fixture'}])
            self.assertEqual(endpoint.call_count, 8)
            self.assertEqual([call.args[0] for call in sleep.call_args_list],
                             [1, 2, 4, 8, 16, 30, 30])

    def test_uncertainty_survives_in_reasoning(self):
        """Surface missing measurements and bound interpretation in the CSV rationale."""
        from test_evidence import fixture
        from campaign_agent.agent import flag_uncertainty
        _, _, evidence, plan = fixture()
        plan['decision_metrics_json'][0]['secondary'].update(
            status='pending', authorization_basis='fixed_cohort_bound')
        flags = flag_uncertainty(plan, evidence, [])
        self.assertEqual(flags, ['missing_or_incomplete_measurement',
                                 'bound_authorization_requires_human_review'])
        self.assertTrue(all(flag in plan['rationale'] for flag in flags))

    def test_remaining_capacity_binds_before_spend_caps(self):
        """Reject spend above projected capacity even when other caps permit it."""
        from test_evidence import fixture
        from campaign_agent.planning import allocate
        from campaign_agent.validation import validate
        corpus, request, evidence, plan = fixture()
        result = allocate(corpus, request, evidence, [{'delivery_ids': ['delivery_test']}])
        self.assertEqual(result['allocations'][0]['allocation_usd'], 32)
        plan['allocations_json'][0]['allocation_usd'] = 33
        plan['unallocated_budget_usd'] = 67
        self.assertTrue(any('capacity' in error.lower()
                            for error in validate(corpus, request, evidence, plan)))
