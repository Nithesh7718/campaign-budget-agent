"""Regression tests for Responses tool continuation and JSON formatting."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from campaign_agent.model import OpenAI, RateLimiter, estimate_tokens


class ResponsesAdapterTests(unittest.TestCase):
    def test_image_transport_size_is_not_text_token_cost(self):
        """Verify image transport size is not text token cost."""
        small = [{'role':'user','content':[{'type':'text','text':'Inspect the ad'},
                  {'type':'image_url','image_url':{'url':'data:image/jpeg;base64,AAAA'}}]}]
        large = json.loads(json.dumps(small))
        large[0]['content'][1]['image_url']['url'] += 'A' * 1000000
        self.assertEqual(estimate_tokens(small, output_budget=3000), estimate_tokens(large, output_budget=3000))
        self.assertLess(estimate_tokens(large, output_budget=3000), 6000)

    def test_reasoning_tools_continue_response_and_preserve_usage(self):
        """Verify reasoning tools continue response and preserve usage."""
        results = [
            {'id': 'resp_one', 'model': 'gpt-5.4-mini-test', 'usage': {'input_tokens': 20, 'output_tokens': 5, 'total_tokens': 25},
             'output': [{'type': 'function_call', 'call_id': 'call_one', 'name': 'calculate', 'arguments': '{}'}]},
            {'id': 'resp_two', 'model': 'gpt-5.4-mini-test', 'usage': {'input_tokens': 30, 'output_tokens': 10, 'total_tokens': 40},
             'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': '{"ok":true}'}]}]}]
        requests = []
        class Response:
            headers = {}
            def __init__(self, result):
                """Store synthetic state for this offline test double."""
                self.result = result
            def __enter__(self):
                """Return the fake response for the transport context manager."""
                return self
            def __exit__(self, *args):
                """Close the response fixture without suppressing errors."""
                pass
            def read(self):
                """Supply the response fixture as encoded JSON."""
                return json.dumps(self.result).encode()
        def urlopen(request, **kwargs):
            """Capture transport payloads while returning canned responses."""
            requests.append(request)
            return Response(results.pop(0))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'offline-dummy-not-a-credential', 'OPENAI_MODEL': 'gpt-5.4-mini'}), \
             patch('urllib.request.urlopen', urlopen), patch.object(RateLimiter, 'acquire'):
            client = OpenAI()
            messages = [{'role':'system','content':'Return the required JSON.'}, {'role':'user','content':'Calculate first.'}]
            first = client.complete(messages, tools=[{'type':'function','function':{'name':'calculate','parameters':{'type':'object','properties':{}}}}], json_mode=True)
            messages += [first, {'role':'tool','tool_call_id':'call_one','content':'{"result":1}'}]
            final = client.complete(messages, json_mode=True)
        self.assertTrue(requests[0].full_url.endswith('/responses'))
        body = json.loads(requests[0].data)
        self.assertEqual(body['reasoning']['effort'], 'medium')
        self.assertEqual(body['tools'][0]['name'], 'calculate')
        self.assertTrue(any('JSON' in str(m.get('content')) for m in body['input']))
        continued = json.loads(requests[1].data)
        self.assertEqual(continued['previous_response_id'], 'resp_one')
        self.assertEqual(continued['input'][0]['type'], 'function_call_output')
        self.assertFalse(any(x.get('type') == 'function_call' for x in continued['input']))
        self.assertEqual(final['content'], '{"ok":true}')
        self.assertEqual(client.calls[1]['usage']['prompt_tokens'], 30)


if __name__ == '__main__':
    unittest.main()
