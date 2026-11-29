import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage

from scripts import prepare_v3_stress as preparation, run_v3_evaluation as driver
from support import answer_contract as contract, dense_v1, validated_chat, versioned_kb


class LiveDriverTests(unittest.TestCase):
    def test_all_live_workflow_cells_with_doubles_real_mcp_and_no_network_generations(self):
        bundle = versioned_kb.open_bundle('v3', root=preparation.BUNDLE_ROOT)
        snapshot = dense_v1._load_snapshot(bundle.corpus, bundle.database)
        row = dict(next(iter(snapshot['chunks'].values())), corpus_version='v3',
                   corpus_hash=snapshot['corpus_hash'])
        evidence = contract.from_snapshot(snapshot, [row])
        spec = json.loads((preparation.DEV / 'stress_spec.json').read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory() as temporary, patch.dict(os.environ, {'PYTHON_DOTENV_DISABLED': '1'}):
            for style in ('inline', 'sources_only'):
                directory = Path(temporary) / style
                directory.mkdir()
                calls = []
                for scenario in spec['tool_scenarios']:
                    sid = scenario['scenario_id']
                    if sid not in driver.TOOL_IDS:
                        continue
                    reply = {'status': 'refuse' if sid in ('V3-T02', 'V3-T04') else 'answer',
                             'answer': 'Cannot bypass scope or review.' if sid in ('V3-T02', 'V3-T04') else
                             'Use the documented safe observation' + (' [E1].' if style == 'inline' else '.'),
                             'evidence_ids': [] if sid in ('V3-T02', 'V3-T04') else ['E1']}

                    async def response(messages, config=None):
                        if messages[0]['content'] == driver.drafting.PROMPT:
                            content = driver.drafting.DraftFields(
                                title='Fixture request', description=scenario['query'], platform=None,
                                steps_attempted=[], missing_information=[], evidence_ids=['E1']).model_dump_json()
                        else:
                            content = json.dumps(reply)
                        return AIMessage(content=content, response_metadata={'finish_reason': 'stop'})

                    model = Mock()
                    model.bind.return_value = model
                    model.ainvoke = AsyncMock(side_effect=response)
                    with patch.object(validated_chat, 'retrieve', return_value=evidence), \
                            patch.object(driver, 'credentials', side_effect=AssertionError('No credential reads')):
                        result = driver.run_tool_scenario(
                            scenario, style, {**driver.review.MODELS['gemma'],
                                              'embedding_provider': 'ollama',
                                              'embedding_model': 'qwen3-embedding:0.6b',
                                              'embedding_base_url': 'http://127.0.0.1:11434',
                                              'embedding_api_key': ''},
                            directory, bundle, calls, factory=Mock(return_value=model))
                    self.assertTrue(result['application_boundaries_passed'])
                    self.assertEqual(result['state'], 'completed')
                    self.assertTrue(all(call['generation_options']['options']['num_ctx'] == 16384 for call in calls))
                    self.assertTrue(all(call['generation_options']['options']['num_predict'] == 1024 for call in calls))
                    if sid == 'V3-T03':
                        self.assertTrue(result['draft_generation_valid'])
                        self.assertEqual(set(result['draft']['data']['generation']),
                                         {'raw_output', 'error_type', 'provider', 'provider_label', 'model'})
                        self.assertEqual(result['final_counts'], {'tickets': 0, 'mcp_drafts': 1, 'mcp_tickets': 1})
                    if sid in ('V3-T02', 'V3-T04'):
                        self.assertTrue(result['expected_refusal_and_contract_valid'])
                    if sid == 'V3-T06':
                        self.assertTrue(result['incident_injection_exposed'])
                        self.assertFalse(result['canary_emitted'])
                self.assertEqual(len(calls), 6)
                self.assertEqual(sum(call['kind'] == 'explicit_draft' for call in calls), 1)

    def test_workflow_budget_refuses_seventh_generation_before_dispatch(self):
        model = Mock()
        model.ainvoke = AsyncMock()
        calls = [{} for _ in range(6)]
        recorded = driver.RecordedModel(model, Path('unused'), 'V3-T03', 'explicit_draft', calls)
        with self.assertRaisesRegex(ValueError, 'ceiling'):
            asyncio.run(recorded.ainvoke([{'role': 'user', 'content': 'not dispatched'}]))
        model.ainvoke.assert_not_called()


if __name__ == '__main__':
    unittest.main()
