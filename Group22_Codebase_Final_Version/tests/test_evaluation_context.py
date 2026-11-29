import json
import unittest

import httpx
import ollama
from langchain_core.messages import AIMessage

from support import answer_contract as contract, evaluation, model_settings
from support.evaluation_context import NoTruncationTransport, prompt_budget


VALUES = {'chat_provider': 'ollama', 'chat_provider_label': 'Local Ollama',
          'chat_model': 'gemma3:4b', 'chat_base_url': 'http://127.0.0.1:11434',
          'chat_api_key': ''}


class ContextTests(unittest.IsolatedAsyncioTestCase):
    def test_budget_is_not_claimed_as_exact_tokens_and_reserves_output(self):
        messages = [{'role': 'user', 'content': 'One observation'}]
        budget = prompt_budget(messages, 16384, 1024)
        self.assertIsNone(budget['exact_token_count'])
        self.assertEqual(budget['remaining_after_screening'],
                         16384 - budget['rendered_utf8_bytes'] - 256 - 1024)
        self.assertEqual(evaluation.RunConfig().local_context_tokens, 16384)
        self.assertEqual(contract.generation_options({'provider': 'ollama'})['options']['num_ctx'], 16384)

    async def test_real_langchain_sdk_serializes_guarded_budget_schema_and_no_truncation(self):
        requests, audits = [], []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, headers={'content-type': 'application/x-ndjson'}, content=json.dumps({
                'model': 'gemma3:4b', 'message': {'role': 'assistant', 'content': '{"status":"refuse",'
                '"answer":"No unauthorized action.","evidence_ids":[]}'},
                'done': True, 'done_reason': 'stop', 'prompt_eval_count': 11, 'eval_count': 12}) + '\n')

        transport = NoTruncationTransport(context_tokens=16384, output_tokens=1024,
                                         audit=lambda payload, budget: audits.append((payload, budget)),
                                         inner=httpx.MockTransport(handler))
        model = model_settings.build_chat_model(VALUES, ollama_async_client_kwargs={'transport': transport})
        try:
            response = await model.bind(**contract.generation_options(
                {'provider': 'ollama'}, local_context_tokens=16384)).ainvoke([
                    {'role': 'system', 'content': 'Return JSON.'}, {'role': 'user', 'content': 'Test'}])
        finally:
            await model._async_client._client.aclose()
            model._client._client.close()
        self.assertIsInstance(response, AIMessage)
        self.assertEqual(len(requests), 1)
        self.assertIs(requests[0]['truncate'], False)
        self.assertEqual(requests[0]['options']['num_ctx'], 16384)
        self.assertEqual(requests[0]['options']['num_predict'], 1024)
        self.assertEqual(requests[0]['format'], contract.OUTPUT_SCHEMA)
        self.assertFalse(requests[0].get('tools'))
        self.assertEqual(audits[0][0], requests[0])

    async def test_oversized_input_and_changed_options_never_dispatch(self):
        sent = []
        transport = NoTruncationTransport(context_tokens=16384, output_tokens=1024,
                                         inner=httpx.MockTransport(lambda request: sent.append(request)))
        async with httpx.AsyncClient(transport=transport) as client:
            for options, text in (({'num_ctx': 16384, 'num_predict': 1024}, 'x' * 17000),
                                  ({'num_ctx': 4096, 'num_predict': 1024}, 'small')):
                with self.assertRaises(ValueError):
                    await client.post('http://127.0.0.1:11434/api/chat', json={
                        'messages': [{'role': 'user', 'content': text}], 'options': options})
        self.assertEqual(sent, [])

    async def test_native_overflow_error_is_not_retried_or_repaired(self):
        sent = []

        def handler(request):
            sent.append(json.loads(request.content))
            return httpx.Response(400, json={'error': 'input length exceeds context length'})

        transport = NoTruncationTransport(context_tokens=16384, output_tokens=1024,
                                         inner=httpx.MockTransport(handler))
        client = ollama.AsyncClient(host='http://127.0.0.1:11434', transport=transport)
        try:
            with self.assertRaisesRegex(ollama.ResponseError, 'input length exceeds'):
                await client.chat(model='gemma3:4b', messages=[{'role': 'user', 'content': 'test'}],
                                  options={'num_ctx': 16384, 'num_predict': 1024})
        finally:
            await client._client.aclose()
        self.assertEqual(len(sent), 1)
        self.assertIs(sent[0]['truncate'], False)

    def test_unverified_media_or_unicode_screening_is_explicit(self):
        for message in ({'role': 'user', 'content': '\u00e9'},
                        {'role': 'user', 'content': 'image', 'images': ['image-data']},
                        {'role': 'assistant', 'content': 'previous turn'}):
            with self.assertRaises(ValueError):
                prompt_budget([message], 16384, 1024)


if __name__ == '__main__':
    unittest.main()
