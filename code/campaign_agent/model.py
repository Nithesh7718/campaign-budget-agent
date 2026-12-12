"""Minimal OpenAI client with auditable usage and bounded retries."""
import json
import os
import time
import threading
import re
from collections import defaultdict, deque
import urllib.error
import urllib.request


def estimate_tokens(messages, tools=None, output_budget=10000):
    """Base64 transport bytes are not image-model input tokens."""
    images = 0
    compact = []
    for message in messages:
        item = dict(message)
        if isinstance(item.get('content'), list):
            content = []
            for block in item['content']:
                if block.get('type') == 'image_url':
                    images += 1
                    content.append({'type': 'image_url', 'image_url': {'url': '[image]'}})
                else:
                    content.append(block)
            item['content'] = content
        compact.append(item)
    return len(json.dumps(compact)) // 3 + len(json.dumps(tools or [])) // 3 + images * 2500 + output_budget


class RateLimiter:
    """Shared conservative rolling token reservations across worker threads."""
    lock = threading.Lock()
    reservations = defaultdict(deque)
    pauses = defaultdict(float)
    observed_limits = {}
    queue = defaultdict(deque)

    @classmethod
    def acquire(cls, model, estimated_tokens):
        """Reserve tokens in FIFO order to share provider capacity across workers."""
        ticket = object()
        with cls.lock:
            cls.queue[model].append(ticket)
        while True:
            with cls.lock:
                limit = int(os.getenv('OPENAI_TPM') or cls.observed_limits.get(model, 280000))
                now = time.monotonic()
                ledger = cls.reservations[model]
                while ledger and ledger[0][0] <= now - 60:
                    ledger.popleft()
                delay = max(0, cls.pauses[model] - now)
                reservation = min(estimated_tokens, limit)
                if sum(n for _,n in ledger) + reservation > limit and ledger:
                    delay = max(delay, ledger[0][0] + 60 - now)
                if delay <= 0 and cls.queue[model][0] is ticket:
                    cls.queue[model].popleft()
                    ledger.append((now, reservation))
                    return
            time.sleep(min(1, max(.1, delay)))

    @classmethod
    def pause(cls, model, seconds):
        """Apply a provider-requested cooldown to callers of the same model."""
        with cls.lock:
            cls.pauses[model] = max(cls.pauses[model], time.monotonic() + seconds)

    @classmethod
    def observe(cls, model, headers):
        """Update the local token ceiling from the provider response."""
        value = headers.get('x-ratelimit-limit-tokens')
        if value and str(value).isdigit():
            with cls.lock:
                cls.observed_limits[model] = max(1, int(int(value) * .65))


class OpenAI:
    def __init__(self):
        """Read model configuration and initialize a per-request client."""
        self.key = os.environ.get('OPENAI_API_KEY')
        if not self.key:
            raise RuntimeError('OPENAI_API_KEY is not configured. No predictions were generated.')
        self.base = os.environ.get('OPENAI_BASE_URL', 'https://api.openai.com/v1').rstrip('/')
        self.model = os.environ.get('OPENAI_MODEL', 'gpt-5.4-mini')
        self.vision_model = os.environ.get('OPENAI_VISION_MODEL', 'gpt-4.1')
        self.judge_model = os.environ.get('OPENAI_JUDGE_MODEL', 'gpt-5.4-mini')
        self.calls = []
        self.sessions = {}

    def complete(self, messages, model=None, tools=None, json_mode=False, purpose='plan'):
        """Send a model turn and retain usage for audit and cost reporting."""
        selected = model or self.model
        output_budget = 3000 if purpose == 'vision' else 10000
        responses_api = selected.startswith(('gpt-5', 'o3', 'o4'))
        if responses_api:
            payload = {'model': selected, 'reasoning': {'effort': 'medium'}, 'max_output_tokens': output_budget,
                       'instructions': '\n'.join(m['content'] for m in messages if m['role'] == 'system')}
            prior = self.sessions.get(purpose)
            incoming = messages
            if prior and len(messages) > prior['message_count']:
                payload['previous_response_id'] = prior['response_id']
                incoming = messages[prior['message_count']:]
                # The previous response already contains this assistant turn.
                if incoming and incoming[0]['role'] == 'assistant':
                    incoming = incoming[1:]
            inputs = []
            for message in incoming:
                if message['role'] == 'system':
                    continue
                if message['role'] == 'tool':
                    inputs.append({'type': 'function_call_output', 'call_id': message['tool_call_id'], 'output': message['content']})
                elif message.get('tool_calls'):
                    for call in message['tool_calls']:
                        inputs.append({'type': 'function_call', 'call_id': call['id'], **call['function']})
                else:
                    inputs.append({'role': message['role'], 'content': message.get('content') or ''})
            payload['input'] = inputs
            if tools:
                payload['tools'] = [{'type': 'function', **t['function'], 'strict': False} for t in tools]
            if json_mode:
                payload['text'] = {'format': {'type': 'json_object'}}
                inputs.append({'role': 'user', 'content': 'When finalizing, return the requested JSON object. Function tool calls are available for evidence and calculations.'})
            route = '/responses'
        else:
            payload = {'model': selected, 'messages': messages, 'max_completion_tokens': output_budget, 'temperature': 0}
            if tools:
                payload['tools'] = tools
            if json_mode:
                payload['response_format'] = {'type': 'json_object'}
            route = '/chat/completions'
        body = json.dumps(payload).encode()
        estimated_tokens = estimate_tokens(messages, tools, output_budget)
        max_attempts = 8
        for attempt in range(max_attempts):
            RateLimiter.acquire(selected, estimated_tokens)
            request = urllib.request.Request(self.base + route, data=body,
                headers={'Authorization': 'Bearer ' + self.key, 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    rate_limits = {name: response.headers[name] for name in
                        ('x-ratelimit-limit-requests', 'x-ratelimit-limit-tokens', 'x-ratelimit-remaining-tokens')
                        if response.headers.get(name) is not None}
                    RateLimiter.observe(selected, rate_limits)
                    result = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                try:
                    error = json.load(exc).get('error', {})
                except (ValueError, AttributeError):
                    error = {}
                if exc.code not in (429, 500, 502, 503, 504) or attempt == max_attempts - 1:
                    # Report only bounded error categories, never provider messages
                    # that can echo credentials or request text.
                    category = None
                    try:
                        value = error.get('code')
                        if value in ('invalid_api_key', 'insufficient_quota', 'model_not_found', 'rate_limit_exceeded'):
                            category = value
                    except (ValueError, AttributeError):
                        pass
                    suffix = f' ({category})' if category else ''
                    if exc.code == 400:
                        detail = str(error.get('message', '')).replace(self.key, '[REDACTED]')[:400]
                        suffix += ': ' + detail
                    raise RuntimeError(f'Model endpoint returned HTTP {exc.code}{suffix}; check provider configuration.') from None
                try:
                    retry = re.search(r'try again in ([\d.]+)(ms|s|m)', error.get('message', ''), re.I)
                    suggested = float(retry[1]) * {'ms': .001, 's': 1, 'm': 60}[retry[2].lower()] if retry else min(2 ** attempt, 30)
                    delay = max(1, float(exc.headers.get('retry-after', suggested)))
                except ValueError:
                    delay = min(2 ** attempt, 30)
                if exc.code == 429:
                    RateLimiter.pause(selected, delay)
                until = time.monotonic() + max(0, delay)
                while time.monotonic() < until:
                    time.sleep(min(30, max(0, until-time.monotonic())))
            except (TimeoutError, urllib.error.URLError):
                if attempt == max_attempts - 1:
                    raise RuntimeError('Model endpoint unavailable after eight attempts.') from None
                time.sleep(min(2 ** attempt, 30))
        if responses_api:
            raw_usage = result.get('usage', {})
            usage = {'prompt_tokens': raw_usage.get('input_tokens', 0), 'completion_tokens': raw_usage.get('output_tokens', 0),
                     'total_tokens': raw_usage.get('total_tokens', 0), 'raw': raw_usage}
            self.sessions[purpose] = {'response_id': result['id'], 'message_count': len(messages)}
            texts, calls = [], []
            for item in result.get('output', []):
                if item['type'] == 'function_call':
                    calls.append({'id': item['call_id'], 'type': 'function', 'function': {'name': item['name'], 'arguments': item['arguments']}})
                elif item['type'] == 'message':
                    texts.extend(c['text'] for c in item.get('content', []) if c['type'] == 'output_text')
            message = {'role': 'assistant', 'content': ''.join(texts) or None}
            if calls:
                message['tool_calls'] = calls
        else:
            usage = result.get('usage', {})
            message = result['choices'][0]['message']
        self.calls.append({'provider': 'OpenAI' if self.base == 'https://api.openai.com/v1' else 'OpenAI-compatible',
                           'model': result.get('model', payload['model']),
                           'purpose': purpose, 'usage': usage,
                           'response_id': result.get('id'), 'rate_limits': rate_limits})
        return message
