"""Exercise orchestration and reports with an explicitly fake model, offline."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_agent.agent import run_case
from campaign_agent.data import Corpus

DATA = Path(__file__).resolve().parents[2] / 'dataset'


@unittest.skipUnless(DATA.is_dir(), 'Supplied corpus is not installed')
class WorkflowTests(unittest.TestCase):
    def test_tool_loop_csv_and_independent_report(self):
        """Verify tool loop csv and independent report."""
        corpus = Corpus(DATA)
        request = next(r for r in corpus.requests() if not corpus.evidence(r)['comparisons'])
        plan = {'case_id': request['case_id'], 'allocations_json': [],
                'unallocated_budget_usd': float(request['budget_usd']),
                'decision_metrics_json': [], 'creative_recommendations_json': [],
                'comparisons_json': [], 'evidence_refs_json': [{'source_id': request['case_id'], 'detail': 'Offline workflow fixture only.'}],
                'rationale': 'OFFLINE MOCK: no actual marketing recommendation.'}

        class FakeOpenAI:
            judge_model = 'offline-mock'
            def __init__(self):
                """Store synthetic state for this offline test double."""
                self.calls = []
                self.step = 0
            def complete(self, messages, **kwargs):
                """Return the scripted model result for this offline test."""
                self.calls.append({'provider': 'TEST', 'model': 'offline-mock', 'purpose': kwargs.get('purpose', 'plan'), 'usage': {'prompt_tokens': 1, 'completion_tokens': 1}})
                if kwargs.get('purpose') == 'judge':
                    return {'role': 'assistant', 'content': '{"verdict":"pass","reasons":["Offline mock only"]}'}
                self.step += 1
                if self.step == 1:
                    return {'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'offline_call', 'type': 'function', 'function': {'name': 'validate_plan', 'arguments': json.dumps({'plan': plan})}}]}
                return {'role': 'assistant', 'content': json.dumps(plan)}

        trace = run_case(corpus, request, FakeOpenAI())
        self.assertEqual(trace['status'], 'complete')
        self.assertEqual(trace['events'][1]['result'], {'errors': []})
        self.assertEqual(len(trace['model_calls']), 3)
        code = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('run_entry', code/'main.py')
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        spec2 = importlib.util.spec_from_file_location('eval_entry', code/'evaluation/main.py')
        evaluator = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(evaluator)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dataset = root/'dataset'
            dataset.mkdir()
            for path in DATA.iterdir():
                (dataset/path.name).symlink_to(path, target_is_directory=path.is_dir())
            # Use a dedicated CSV; leave the release dataset intact.
            import csv
            with (dataset/'offline_requests.csv').open('w', newline='') as handle:
                writer = csv.DictWriter(handle, fieldnames=list(request))
                writer.writeheader()
                writer.writerow(request)
            output, traces, reports = root/'offline.csv', root/'traces', root/'reports'
            argv = ['main.py', '--dataset', str(dataset), '--requests', 'offline_requests.csv', '--output', str(output), '--traces', str(traces)]
            with patch.object(entry, 'OpenAI', FakeOpenAI), patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(entry.main(), 0)
            argv2 = ['evaluation/main.py', '--dataset', str(dataset), '--requests', 'offline_requests.csv', '--output', str(output), '--traces', str(traces), '--reports', str(reports)]
            with patch.object(sys, 'argv', argv2), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluator.main(), 0)
            self.assertIn('1 / 1 passed', (reports/'evaluation.md').read_text())
            self.assertIn('unknown', (reports/'usage_report.md').read_text())
            # A semantic failure cannot become a pass just because reasons is empty.
            trace_path = traces/(request['case_id'] + '.json')
            stored = json.loads(trace_path.read_text())
            stored['judge'] = {'verdict': 'fail', 'reasons': []}
            trace_path.write_text(json.dumps(stored))
            with patch.object(sys, 'argv', argv2), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluator.main(), 1)
            # A post-generation CSV edit must fail trace equality checks.
            output.write_text(output.read_text().replace('OFFLINE MOCK:', 'TAMPERED MOCK:'))
            with patch.object(sys, 'argv', argv2), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluator.main(), 1)

            class InvalidModel(FakeOpenAI):
                def complete(self, messages, **kwargs):
                    """Simulate a model that never returns a valid plan."""
                    return {'role': 'assistant', 'content': '{}'}

            error_stream = io.StringIO()
            with patch.object(entry, 'OpenAI', InvalidModel), patch.object(sys, 'argv', argv), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(error_stream):
                self.assertEqual(entry.main(), 1)
            self.assertIn('Human review required', error_stream.getvalue())
            with output.open(newline='') as handle:
                fallback = next(csv.DictReader(handle))
            self.assertEqual(json.loads(fallback['allocations_json']), [])
            self.assertEqual(float(fallback['unallocated_budget_usd']), float(request['budget_usd']))
            self.assertIn('invalid_model_plan', fallback['rationale'])
            self.assertEqual(json.loads(trace_path.read_text())['status'], 'fallback')
            with patch.object(sys, 'argv', argv2), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(evaluator.main(), 1)
            self.assertIn('0 / 1 passed', (reports/'evaluation.md').read_text())


if __name__ == '__main__':
    unittest.main()
