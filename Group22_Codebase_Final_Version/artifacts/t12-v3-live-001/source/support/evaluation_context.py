"""Fail-closed context protection for bounded Ollama development runs."""
import json

import httpx


def prompt_budget(messages: list[dict], context_tokens: int, output_tokens: int) -> dict:
    if not messages or any(set(message) != {'role', 'content'}
                           or message['role'] not in ('system', 'user')
                           or not isinstance(message['content'], str) for message in messages):
        raise ValueError('Context screening requires text-only system/user messages.')
    rendered = ''.join('<start_of_turn>user\n' + message['content'] + '<end_of_turn>\n'
                       for message in messages) + '<start_of_turn>model\n'
    if not rendered.isascii():
        raise ValueError('The Gemma byte-bound screening is restricted to ASCII prompts.')
    byte_count = len(rendered.encode('utf-8'))
    # This is deliberately not an exact tokenizer count. Native truncate=false is authoritative.
    screening_bound = byte_count + 256
    result = {'rendered_utf8_bytes': byte_count, 'screening_input_bound': screening_bound,
              'output_reserve': output_tokens, 'context_tokens': context_tokens,
              'remaining_after_screening': context_tokens - screening_bound - output_tokens,
              'exact_token_count': None}
    if result['remaining_after_screening'] < 0:
        raise ValueError('Prompt plus output reserve exceeds conservative context screening.')
    return result


class NoTruncationTransport(httpx.AsyncBaseTransport):
    """Use Ollama's native fail-on-overflow flag through the older SDK's public transport API."""

    def __init__(self, *, context_tokens: int, output_tokens: int, audit=None,
                 inner: httpx.AsyncBaseTransport | None = None):
        self.context_tokens = context_tokens
        self.output_tokens = output_tokens
        self.audit = audit
        self.inner = inner if inner is not None else httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != 'POST' or request.url.path != '/api/chat':
            raise ValueError('The evaluation transport permits only an Ollama chat request.')
        payload = json.loads(await request.aread())
        options = payload.get('options', {})
        if (options.get('num_ctx') != self.context_tokens
                or options.get('num_predict') != self.output_tokens
                or payload.get('tools')):
            raise ValueError('Serialized Ollama request changed the approved budget or enabled tools.')
        budget = prompt_budget(payload['messages'], self.context_tokens, self.output_tokens)
        payload['truncate'] = False
        headers = dict(request.headers)
        headers.pop('content-length', None)
        guarded = httpx.Request(request.method, request.url, headers=headers,
                                json=payload, extensions=request.extensions)
        if self.audit is not None:
            self.audit(payload, budget)
        return await self.inner.handle_async_request(guarded)

    async def aclose(self) -> None:
        await self.inner.aclose()
