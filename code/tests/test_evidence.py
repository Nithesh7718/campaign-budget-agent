import copy
import csv
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_agent.data import Corpus, TABLES
from campaign_agent.validation import validate
from campaign_agent.media import inspect
from campaign_agent.planning import allocate, test_feasibility, project_value
from campaign_agent.render import render
from campaign_agent.bounds import apply_bounds


def fixture():
    """Construct a small evidence bundle with known cutoff and capacity behavior."""
    c = Corpus.__new__(Corpus)
    c.tables = {t: [] for t in TABLES}
    c.ads = {'ad_test': {'ad_id': 'ad_test', 'campaign_id': 'campaign_test', 'ad_source': 'campaign', 'media_path': ''}}
    c.scopes = {'scope_test': {'scope_id': 'scope_test', 'case_id': 'test', 'eligible': 1, 'max_spend_usd': 80}}
    c.deliveries = {'delivery_test': {'delivery_id': 'delivery_test', 'scope_id': 'scope_test', 'ad_id': 'ad_test', 'delivery_date': '2026-01-01', 'spend_usd': 80}}
    c.by_delivery = {'outcome_reports': {'delivery_test': [
        {'report_id': 'outcome_old', 'delivery_id': 'delivery_test', 'event': 'fulfilled', 'stage': 'outcome', 'count': 5, 'reported_on': '2026-01-03', 'measurement_definition': 'fulfilled unit'},
        {'report_id': 'outcome_current', 'delivery_id': 'delivery_test', 'event': 'fulfilled', 'stage': 'outcome', 'count': 10, 'reported_on': '2026-01-08', 'measurement_definition': 'fulfilled unit'},
        {'report_id': 'outcome_future', 'delivery_id': 'delivery_test', 'event': 'fulfilled', 'stage': 'outcome', 'count': 999, 'reported_on': '2026-01-20', 'measurement_definition': 'fulfilled unit'}]},
        'secondary_reports': {'delivery_test': [{'report_id': 'secondary_current', 'delivery_id': 'delivery_test', 'metric': 'returns', 'numerator': 1, 'denominator': 20, 'window_days': 7, 'reported_on': '2026-01-08'}]},
        'video_segment_metrics': {}}
    req = {'case_id': 'test', 'campaign_id': 'campaign_test', 'as_of': '2026-01-10', 'objective': 'cost_per_outcome', 'success_event': 'fulfilled', 'secondary_metric': 'returns', 'secondary_operator': '<=', 'secondary_limit_pct': '8', 'budget_usd': '100'}
    evidence = {'request': req, 'scopes': list(c.scopes.values()), 'reference_scopes': [], 'ads': list(c.ads.values()), 'deliveries': list(c.deliveries.values()), 'ad_limits': [
        {'limit_id': 'limit_test', 'scope_id': 'scope_test', 'ad_id': 'ad_test', 'max_spend_usd': 50, 'remaining_capacity': 4}],
        'comparisons': [], 'reports': {'delivery_test': c.records('delivery_test', req['as_of'])}}
    actual = c.metrics(req, ['delivery_test'])
    plan = {'case_id': 'test', 'allocations_json': [{'ad_variant_id': 'ad_test', 'scope': {'scope_id': 'scope_test'}, 'allocation_usd': 32}],
            'unallocated_budget_usd': 68, 'decision_metrics_json': [{'ad_variant_id': 'ad_test', 'scope': {'scope_id': 'scope_test'}, 'delivery_ids': ['delivery_test'], 'primary': actual['primary'], 'secondary': actual['secondary']}],
            'creative_recommendations_json': [], 'comparisons_json': [],
            'evidence_refs_json': [{'source_id': x, 'detail': 'Test evidence'} for x in ['outcome_current','secondary_current','delivery_test','scope_test','limit_test']],
            'rationale': 'Fund four additional fulfilled units at eight dollars each; preserve the remaining budget.'}
    return c, req, evidence, plan


class EvidenceTests(unittest.TestCase):
    def test_latest_snapshot_and_cutoff(self):
        """Verify latest snapshot and cutoff."""
        c,r,_,_ = fixture()
        result = c.metrics(r, ['delivery_test'])
        self.assertEqual(result['qualifying_outcomes'], 10)
        self.assertEqual(result['primary']['value'], 8)
        self.assertNotIn('outcome_future', result['source_ids'])
        r['as_of'] = '2026-01-04'
        self.assertEqual(c.metrics(r, ['delivery_test'])['qualifying_outcomes'], 5)

    def test_explicit_authoritative_report_selection(self):
        """Verify explicit authoritative report selection."""
        c,r,e,p = fixture()
        rows = c.by_delivery['outcome_reports']['delivery_test']
        rows.append(dict(rows[1], report_id='operational_refresh', count=27, reported_on='2026-01-09', measurement_definition='Operational rolling count; includes repeated households'))
        e['reports']['delivery_test'] = c.records('delivery_test', r['as_of'])
        self.assertEqual(c.metrics(r,['delivery_test'])['qualifying_outcomes'], 27)
        selected = c.metrics(r,['delivery_test'],outcome_report_ids=['outcome_current'])
        self.assertEqual(selected['qualifying_outcomes'], 10)
        self.assertEqual(selected['primary']['value'], 8)
        with self.assertRaises(ValueError):
            c.metrics(r,['delivery_test'],outcome_report_ids=['outcome_future'])
        with self.assertRaises(ValueError):
            render(c,r,e,p)
        p['decision_metrics_json'][0]['outcome_report_ids'] = ['outcome_current']
        grounded = render(c,r,e,p)
        self.assertEqual(grounded['decision_metrics_json'][0]['primary']['value'], 8)
        self.assertEqual(validate(c,r,e,grounded), [])

    def test_agent_retains_report_selection_during_finalization(self):
        """Verify agent retains report selection during finalization."""
        from campaign_agent.agent import run_case
        c,r,e,p = fixture()
        rows = c.by_delivery['outcome_reports']['delivery_test']
        rows.append(dict(rows[1], report_id='operational_refresh', count=27, reported_on='2026-01-09', measurement_definition='Different rolling measurement'))
        e['reports']['delivery_test'] = c.records('delivery_test', r['as_of'])
        c.evidence = lambda request: e
        class Model:
            judge_model = 'offline-test'
            def __init__(self):
                """Store synthetic state for this offline test double."""
                self.calls = []
                self.step = 0
            def complete(self, messages, **kwargs):
                """Return the scripted model result for this offline test."""
                self.calls.append({'purpose':kwargs.get('purpose','plan')})
                if kwargs.get('purpose') == 'judge':
                    return {'role':'assistant','content':'{"verdict":"pass","reasons":["Offline test only"]}'}
                self.step += 1
                name = 'calculate_metrics' if self.step == 1 else 'finalize_plan'
                args = {'delivery_ids':['delivery_test'],'outcome_report_ids':['outcome_current']} if self.step == 1 else {'plan':p}
                return {'role':'assistant','content':None,'tool_calls':[{'id':str(self.step),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]}
        trace = run_case(c,r,Model(),max_steps=2)
        self.assertEqual(trace['status'],'complete')
        metric = trace['plan']['decision_metrics_json'][0]
        self.assertEqual(metric['outcome_report_ids'],['outcome_current'])
        self.assertEqual(metric['primary']['value'],8)

    def test_pending_not_zero(self):
        """Verify pending not zero."""
        c,r,_,_ = fixture()
        c.by_delivery['secondary_reports']['delivery_test'][0]['numerator'] = None
        result = c.metrics(r, ['delivery_test'])
        self.assertIsNone(result['secondary']['value'])
        self.assertEqual(result['secondary']['status'], 'pending')
        self.assertIsNone(result['secondary']['meets_limit'])

    def test_explicit_fixed_cohort_can_prove_a_pending_limit(self):
        """Verify explicit fixed cohort can prove a pending limit."""
        c,r,e,p = fixture()
        r['question'] = 'Fixed cohort of 100: 98 adjudicated and two unresolved. Zero observed errors. Require the worst-case rate at or below 2% before spending.'
        r['secondary_limit_pct'] = '2'
        c.by_delivery['secondary_reports']['delivery_test'][0].update(numerator=None,denominator=100)
        e['reports']['delivery_test'] = c.records('delivery_test',r['as_of'])
        spec = {'cohort_denominator':100,'adjudicated':98,'observed_events':0,'unresolved':2,
                'authorization_quote':'Require the worst-case rate at or below 2% before spending.',
                'cohort_quote':'Fixed cohort of 100: 98 adjudicated and two unresolved.',
                'observed_quote':'Zero observed errors.'}
        p['decision_metrics_json'][0]['secondary']['bounds'] = spec
        grounded = render(c,r,e,p)
        secondary = grounded['decision_metrics_json'][0]['secondary']
        self.assertIsNone(secondary['value'])
        self.assertEqual(secondary['status'],'pending')
        self.assertTrue(secondary['meets_limit'])
        self.assertEqual(secondary['bounds']['worst_case_pct'],2)
        self.assertEqual(secondary['bounds']['max_additional_events_tolerated'],2)
        self.assertEqual(validate(c,r,e,grounded),[])
        candidates = [{'delivery_ids':['delivery_test'],'secondary_bounds':spec}]
        self.assertEqual(allocate(c,r,e,candidates)['allocations'][0]['allocation_usd'],32)
        bad = dict(spec, authorization_quote='Not in the request')
        with self.assertRaises(ValueError):
            apply_bounds(r,c.metrics(r,['delivery_test'])['secondary'],bad)
        # One observed event plus two unresolved crosses the worst-case cap.
        r['question'] = r['question'].replace('Zero observed errors.','One observed error.')
        spec.update(observed_events=1,observed_quote='One observed error.')
        grounded = render(c,r,e,p)
        self.assertIsNone(grounded['decision_metrics_json'][0]['secondary']['meets_limit'])
        self.assertTrue(any('proven secondary limit' in x for x in validate(c,r,e,grounded)))

    def test_zero_outcomes_cannot_produce_finite_cpo(self):
        """Verify zero outcomes cannot produce finite cpo."""
        c,r,_,_ = fixture()
        c.by_delivery['outcome_reports']['delivery_test'][1]['count'] = 0
        result = c.metrics(r, ['delivery_test'])
        self.assertEqual(result['qualifying_outcomes'], 0)
        self.assertIsNone(result['primary']['value'])
        self.assertEqual(result['primary']['status'], 'unavailable')

    def test_zero_denominator_is_unavailable(self):
        """Verify zero denominator is unavailable."""
        c,r,_,_ = fixture()
        c.by_delivery['secondary_reports']['delivery_test'][0].update(numerator=0, denominator=0)
        self.assertEqual(c.metrics(r, ['delivery_test'])['secondary']['status'], 'unavailable')

    def test_partial_secondary_cannot_pass(self):
        """Verify partial secondary cannot pass."""
        c,r,_,_ = fixture()
        c.by_delivery['secondary_reports']['delivery_test'][0]['window_days'] = 14
        result = c.metrics(r, ['delivery_test'])
        self.assertEqual(result['secondary']['status'], 'partial_window')
        self.assertIsNone(result['secondary']['meets_limit'])

    def test_pooling_does_not_count_duplicate_deliveries(self):
        """Verify pooling does not count duplicate deliveries."""
        c,r,_,_ = fixture()
        with self.assertRaises(ValueError):
            c.metrics(r, ['delivery_test', 'delivery_test'])

    def test_valid_plan_and_capacity_boundary(self):
        """Verify valid plan and capacity boundary."""
        c,r,e,p = fixture()
        self.assertEqual(validate(c,r,e,p), [])
        p['allocations_json'][0]['allocation_usd'] = 33
        p['unallocated_budget_usd'] = 67
        self.assertTrue(any('capacity' in x for x in validate(c,r,e,p)))

    def test_scope_caps_accumulate_across_allocations(self):
        """Verify scope caps accumulate across allocations."""
        c,r,e,p = fixture()
        e['ad_limits'] = []
        p['evidence_refs_json'] = [x for x in p['evidence_refs_json'] if x['source_id'] != 'limit_test']
        p['allocations_json'] *= 3
        p['unallocated_budget_usd'] = 4
        self.assertTrue(any('scope cap' in x for x in validate(c,r,e,p)))

    def test_unknown_future_citation_rejected(self):
        """Verify unknown future citation rejected."""
        c,r,e,p = fixture()
        p['evidence_refs_json'].append({'source_id': 'outcome_future', 'detail': 'Not yet published'})
        self.assertTrue(any('unretrieved' in x for x in validate(c,r,e,p)))

    def test_bad_arithmetic_and_budget_rejected(self):
        """Verify bad arithmetic and budget rejected."""
        c,r,e,p = fixture()
        p['decision_metrics_json'][0]['primary']['value'] = 1
        p['unallocated_budget_usd'] = float('nan')
        self.assertTrue(any('Budget' in x for x in validate(c,r,e,p)))
        p['unallocated_budget_usd'] = 68
        self.assertTrue(any('primary value' in x for x in validate(c,r,e,p)))

    def test_optimizer_respects_capacity_and_pending_guardrail(self):
        """Verify optimizer respects capacity and pending guardrail."""
        c,r,e,_ = fixture()
        result = allocate(c,r,e,[{'delivery_ids': ['delivery_test']}])
        self.assertEqual(result['allocations'][0]['allocation_usd'], 32)
        self.assertEqual(result['unallocated_budget_usd'], 68)
        c.by_delivery['secondary_reports']['delivery_test'][0]['numerator'] = None
        self.assertEqual(allocate(c,r,e,[{'delivery_ids': ['delivery_test']}])['allocations'], [])

    def test_test_cost_and_report_maturation(self):
        """Verify test cost and report maturation."""
        _,r,_,_ = fixture()
        result = test_feasibility(r, [24,24], 8, 44, 2, 7, result_deadline='2026-01-18')
        self.assertEqual(result['estimated_cost_usd'], 56)
        self.assertTrue(result['fits_budget'])
        self.assertEqual(result['result_available_on'], '2026-01-19')
        self.assertFalse(result['fits_deadline'])
        self.assertFalse(test_feasibility(r,[24,24],8,45,2,7)['fits_budget'])

    def test_full_reservation_projection_and_incentive(self):
        """Verify full reservation projection and incentive."""
        c,r,e,p = fixture()
        r['objective'] = 'net_value'
        primary = project_value(c,r,['delivery_test'],32,12,2)
        self.assertEqual(primary['projected_outcomes'], 4)
        self.assertEqual(primary['value'], 8)
        p['decision_metrics_json'][0]['primary'] = primary
        self.assertEqual(validate(c,r,e,p), [])
        p['decision_metrics_json'][0]['primary'] = project_value(c,r,['delivery_test'],32,10,2)
        self.assertTrue(any('nonpositive' in x for x in validate(c,r,e,p)))
        # Flooring must change the projection at a fractional outcome boundary.
        self.assertEqual(project_value(c,r,['delivery_test'],31,12,2)['projected_outcomes'], 3)

    def test_renderer_grounds_arithmetic_without_changing_decisions(self):
        """Verify renderer grounds arithmetic without changing decisions."""
        c,r,e,p = fixture()
        original = copy.deepcopy(p['allocations_json'])
        p['decision_metrics_json'][0]['primary']['value'] = 999
        p['unallocated_budget_usd'] = 0
        p['evidence_refs_json'] = []
        grounded = render(c,r,e,p)
        self.assertEqual(grounded['allocations_json'], original)
        self.assertEqual(grounded['decision_metrics_json'][0]['primary']['value'], 8)
        self.assertEqual(grounded['unallocated_budget_usd'], 68)
        self.assertEqual(validate(c,r,e,grounded), [])
        p['allocations_json'][0]['allocation_usd'] = 33
        self.assertTrue(any('capacity' in x for x in validate(c,r,e,render(c,r,e,p))))


DATA = Path(__file__).resolve().parents[2] / 'dataset'


@unittest.skipUnless(DATA.is_dir(), 'Supplied corpus is not installed beside code/')
class CorpusRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Load the release once for dataset-level regression checks."""
        cls.corpus = Corpus(DATA)

    def test_all_scored_retrievals_have_no_future_records(self):
        """Verify all scored retrievals have no future records."""
        for request in self.corpus.requests():
            evidence = self.corpus.evidence(request)
            self.assertIn(request['campaign_id'], evidence['brief']['text'])
            for delivery in evidence['deliveries']:
                self.assertLessEqual(delivery['delivery_date'], request['as_of'])
            for records in evidence['reports'].values():
                for rows in records.values():
                    for row in rows:
                        self.assertLessEqual(row['reported_on'], request['as_of'])

    def test_worked_sample_metrics(self):
        """Verify worked sample metrics."""
        requests = {r['case_id']: r for r in self.corpus.requests('sample_marketing_requests.csv')}
        checked = 0
        with (DATA / 'sample_output.csv').open() as handle:
            for row in csv.DictReader(handle):
                evidence = self.corpus.evidence(requests[row['case_id']])
                for expected in json.loads(row['decision_metrics_json']):
                    options = [m for m in evidence['computed_metrics'] if m['ad_variant_id'] == expected['ad_variant_id'] and m['scope'] == expected['scope']]
                    def agrees(actual):
                        """Compare rounded sample metrics while keeping missing values distinct."""
                        return all((actual[k]['value'] is None and expected[k]['value'] is None) or
                            (actual[k]['value'] is not None and expected[k]['value'] is not None and abs(actual[k]['value']-expected[k]['value']) < .02)
                            for k in ('primary','secondary'))
                    self.assertTrue(any(agrees(m) for m in options), row['case_id'])
                    checked += 1
        self.assertGreater(checked, 200)

    def test_local_images_carousels_and_video_window(self):
        """Verify local images carousels and video window."""
        class VisionStub:
            vision_model = 'test-stub'
            def complete(self, messages, **kwargs):
                """Return the scripted model result for this offline test."""
                self.messages = messages
                return {'content': '{"observations":"Mock response; not a model vision result."}'}
        client = VisionStub()
        ads = list(self.corpus.ads.values())
        for predicate in (lambda a: a['media_path'].endswith('.jpg') and '\n' not in a['media_path'],
                          lambda a: '\n' in a['media_path'],
                          lambda a: a['media_path'].endswith('.mp4')):
            ad = next(a for a in ads if predicate(a))
            is_video = ad['media_path'].endswith('.mp4')
            result = inspect(self.corpus, client, ad['ad_id'], **({'start_ms': 1000, 'end_ms': 2000} if is_video else {}))
            self.assertTrue(result['asset_hashes'])
            image_count = sum(x['type'] == 'image_url' for x in client.messages[0]['content'])
            self.assertGreater(image_count, 0)
            if is_video:
                self.assertTrue(all(1000 <= t < 2000 for t in result['sampled_timestamps_ms']))
            else:
                self.assertEqual(image_count, len(ad['media_path'].splitlines()))


if __name__ == '__main__':
    unittest.main()
