import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from streamlit.navigation.page import calc_hash
from streamlit.testing.v1 import AppTest

from support import developer, model_settings, store, ticket_workflow as workflow
from tests import test_revised_drafting as fixtures


ACTION = 'Draft a ticket for IT'


class PortalPolishTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp

    def app(self):
        app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
        next(field for field in app.text_input if field.label == 'Username').set_value('alex')
        next(button for button in app.button if button.label == 'Sign in').click().run(timeout=45)
        self.assertFalse(app.exception)
        return app

    def select(self, app, workspace):
        next(item for item in app.button_group if item.label == 'Workspace').set_value(workspace).run(timeout=45)
        self.assertFalse(app.exception)

    def test_new_defaults_and_saved_session_selections(self):
        from support import validated_chat

        with patch.dict(os.environ), patch.object(validated_chat, 'available', return_value=True), \
                patch.object(model_settings, 'build_chat_model') as factory:
            os.environ.pop('SMARTIT_UI_MODE', None)
            app = self.app()
            self.assertEqual(app.session_state['presentation_mode'], 'demo')
            self.assertTrue(app.session_state['validated_chat_enabled'])
            self.assertEqual(app.session_state['validated_chat_retriever'], 'hybrid')
            app._page_hash = calc_hash('developer')
            app.run(timeout=45)
            self.select(app, 'Presentation')
            values = {item.label: item.value for item in app.selectbox}
            self.assertEqual(values['Chat mode'], 'Enhanced')
            self.assertEqual(values['Presentation mode'], 'demo')
            self.assertEqual(values['Enhanced retriever'], 'hybrid')
            next(item for item in app.selectbox if item.label == 'Chat mode').set_value('POC')
            next(item for item in app.selectbox if item.label == 'Enhanced retriever').set_value('dense')
            next(item for item in app.selectbox if item.label == 'Presentation mode').set_value('development')
            next(button for button in app.button if button.label == 'Apply presentation settings').click().run(timeout=45)
            app.run(timeout=45)
            self.assertFalse(app.exception)
            self.assertFalse(app.session_state['validated_chat_enabled'])
            self.assertEqual(app.session_state['validated_chat_retriever'], 'dense')
            self.assertEqual(app.session_state['presentation_mode'], 'development')
            values = {item.label: item.value for item in app.selectbox}
            self.assertEqual(values['Chat mode'], 'POC')
            self.assertEqual(values['Enhanced retriever'], 'dense')
            factory.assert_not_called()

    def test_global_footer_and_copy_on_signed_out_and_both_chat_presentations(self):
        with patch.object(model_settings, 'probe') as probe, \
                patch.object(model_settings, 'build_chat_model') as factory:
            signed_out = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
            self.assertFalse(any('demo' in item.value.lower() for item in signed_out.caption))
            self.assertFalse(any('Synthetic demonstration environment' in item.value
                                 or 'Do not share real credentials' in item.value for item in signed_out.markdown))
            app = self.app()
            self.assertTrue(any('Search our knowledge base or ask the AI assistant for help.' in item.value
                                for item in app.markdown))
            for mode in ('development', 'demo'):
                app.session_state['presentation_mode'] = mode
                for route in ('chat', 'requests', 'developer', 'status'):
                    app._page_hash = calc_hash(route)
                    app.run(timeout=45)
                    self.assertFalse(app.exception)
                    self.assertFalse(any('Synthetic demonstration environment' in item.value
                                         or 'Do not share real credentials' in item.value for item in app.markdown))
                    if route == 'chat':
                        self.assertTrue(any("I'll provide answers with sources. Please don't share passwords."
                                            in item.value for item in app.caption))
                        self.assertFalse(any('Synthetic demonstration knowledge.' in item.value
                                             for item in app.caption))
            probe.assert_not_called()
            factory.assert_not_called()

    def test_cancelled_and_created_drafts_are_hidden_without_deleting_records(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        app = AppTest.from_string(
            "from support import revised_ticket_ui\nrevised_ticket_ui.render_drafts('emp-alex')").run()
        self.assertFalse(app.exception)
        self.assertFalse(app.expander)
        self.assertFalse(app.text_input)
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'CANCELLED')
        with store.connection() as db:
            db.execute("UPDATE mcp_drafts SET state='CREATED' WHERE id=?", (self.draft_id,))
        app.run()
        self.assertFalse(app.exception)
        self.assertFalse(app.expander)
        self.assertEqual(len(workflow.list_drafts('emp-alex')), 1)
        self.assertEqual(store.list_tickets(), [])

    def test_earlier_response_action_opens_existing_draft_without_generation(self):
        script = (
            "import streamlit as st\n"
            "from support import revised_ticket_ui\n"
            "from tests.test_revised_drafting import RESPONSE,QUESTION\n"
            f"message = dict(RESPONSE, core_draft_id={self.draft_id!r})\n"
            "revised_ticket_ui.draft_action(message,'emp-alex',QUESTION,'earlier')\n"
            "revised_ticket_ui.draft_action(RESPONSE,'emp-alex',QUESTION,'later')\n"
            "revised_ticket_ui.render_drafts('emp-alex')\n")
        with patch.object(workflow, 'prepare') as prepare, patch.object(workflow, '_submit') as submit:
            app = AppTest.from_string(script).run()
            self.assertEqual(len([button for button in app.button if button.label == ACTION]), 2)
            next(button for button in app.button if button.key == 'draft_request_earlier').click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state['support_draft_focus'], self.draft_id)
            self.assertTrue(next(item for item in app.expander
                                 if item.label.endswith(' · Draft')).proto.expanded)
            prepare.assert_not_called()
            submit.assert_not_called()
        self.assertEqual(len(workflow.list_drafts('emp-alex')), 1)

    def test_runtime_errors_never_offer_drafting(self):
        with patch.object(workflow, 'prepare') as prepare:
            for message in ({'status': 'runtime_error'}, {'status': 'answer', 'error_code': 'invalid_json'}):
                with self.subTest(message=message):
                    app = AppTest.from_string(
                        "from support import revised_ticket_ui\n"
                        f"revised_ticket_ui.draft_action({message!r},'emp-alex','question','error')").run()
                    self.assertFalse(app.exception)
                    self.assertFalse(app.button)
            prepare.assert_not_called()

    def test_developer_api_probes_require_opt_in_and_stale_model_health_is_removed(self):
        model_settings.save_chat('openai', 'test-model', 'https://example.test/v1', 'test-only-key')
        with patch.object(model_settings, 'probe') as probe:
            app = self.app()
            app._page_hash = calc_hash('developer')
            app.run(timeout=45)
            self.select(app, 'Models')
            self.assertTrue(next(button for button in app.button if button.label == 'Test chat model health').disabled)
            app.session_state['chat_health'] = {
                'provider': 'openai', 'model': 'old-model', 'endpoint': 'https://example.test/v1',
                'ok': True, 'detail': 'STALE RESULT', 'models': [], 'latency_ms': 1}
            app.run(timeout=45)
            self.assertFalse(any('STALE RESULT' in item.value for item in app.success))
            self.assertNotIn('chat_health', app.session_state)
            next(item for item in app.checkbox if item.label == 'Allow a chat API health-test request').check().run()
            self.assertFalse(next(button for button in app.button if button.label == 'Test chat model health').disabled)
            probe.assert_not_called()

    def test_conflicting_key_actions_do_not_save_configuration(self):
        app = self.app()
        app._page_hash = calc_hash('developer')
        app.run(timeout=45)
        self.select(app, 'Models')
        for target in ('chat', 'embedding'):
            with self.subTest(target=target), \
                    patch.object(model_settings, 'save_' + target) as save:
                prefix = 'Chat' if target == 'chat' else 'Embedding'
                next(item for item in app.text_input if item.label == prefix + ' API key').set_value('test-only-key')
                next(item for item in app.checkbox if item.label == f'Clear the stored {target} API key').check()
                next(button for button in app.button if button.label == f'Save {target} model').click().run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any('not both' in item.value for item in app.error))
                save.assert_not_called()

    def test_failed_or_empty_inspection_never_displays_previous_results(self):
        script = "from support import developer\ndeveloper.retrieval_panel()"
        app = AppTest.from_string(script).run()
        app.session_state['retrieval_inspection'] = {
            'query': 'OLD QUERY', 'audience': 'internal', 'mode': 'lexical', 'top_k': 3,
            'at': store.now(), 'duration_ms': 1, 'comparison': None, 'results': []}
        with patch.object(developer, 'search', side_effect=ValueError('forced offline failure')):
            next(item for item in app.text_input if item.label == 'Test query').set_value('new query')
            next(button for button in app.button if button.label == 'Inspect retrieval').click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any('forced offline failure' in item.value for item in app.error))
        self.assertNotIn('retrieval_inspection', app.session_state)
        self.assertFalse(any('OLD QUERY' in item.value for item in app.caption))
        next(item for item in app.text_input if item.label == 'Test query').set_value('')
        next(button for button in app.button if button.label == 'Inspect retrieval').click().run()
        self.assertTrue(any('Enter a test query' in item.value for item in app.warning))

    def test_console_describes_active_chat_capabilities_without_probing(self):
        with patch.object(developer, 'check_components') as check:
            app = AppTest.from_string(
                "import streamlit as st\nfrom support import developer\n"
                "st.session_state.update(validated_chat_enabled=True,validated_chat_retriever='hybrid')\n"
                "developer.console_panel('emp-alex')").run()
            self.assertFalse(app.exception)
            runtime = json.loads(app.json[0].value)
            self.assertEqual(runtime['chat_workflow'], 'validated knowledge base')
            self.assertEqual(runtime['image_input'], 'disabled')
            self.assertEqual(runtime['validated_retriever'], 'hybrid')
            self.assertEqual(runtime['answer_delivery'], 'validated before display')
            check.assert_not_called()

    def test_api_component_checks_require_explicit_opt_in(self):
        model_settings.save_chat('openai', 'test-model', 'https://example.test/v1', 'test-only-key')
        with patch.object(developer, 'check_components') as check:
            app = AppTest.from_string(
                "from support import developer\ndeveloper.console_panel('emp-alex')").run()
            self.assertFalse(app.exception)
            self.assertTrue(next(button for button in app.button if button.label == 'Run component checks').disabled)
            next(item for item in app.checkbox
                 if item.label == 'Allow a chat API request during component checks').check().run()
            self.assertFalse(next(button for button in app.button if button.label == 'Run component checks').disabled)
            check.assert_not_called()

    def test_index_deletion_requires_explicit_confirmation(self):
        index = {'embedding': {'available': True, 'model': 'test-embedding'},
                 'collection': 'test', 'indexed_chunks': 0, 'expected_chunks': 0,
                 'directory': 'test-only', 'error': None, 'built': False, 'collections': []}
        with patch.object(developer.rag, 'index_status', return_value=index), \
                patch.object(developer.rag, 'corpus_stats',
                             return_value={'article_count': 0, 'chunk_count': 0, 'characters': 0, 'articles': []}), \
                patch.object(developer.rag, 'clear_indexes', return_value=0) as clear:
            app = AppTest.from_string("from support import developer\ndeveloper.settings_panel()").run()
            self.assertFalse(app.exception)
            self.assertTrue(next(button for button in app.button if button.label == 'Delete vector indexes').disabled)
            clear.assert_not_called()
            next(item for item in app.checkbox if item.label == 'Confirm deletion of legacy vector indexes').check().run()
            next(button for button in app.button if button.label == 'Delete vector indexes').click().run()
            self.assertFalse(app.exception)
            clear.assert_called_once()

    def test_activation_audit_event_is_written_before_success_rerun(self):
        from support import validated_chat, versioned_kb

        with patch.object(validated_chat, 'available', return_value=True), \
                patch.object(versioned_kb, 'resolve_active', return_value=SimpleNamespace(version='v2')), \
                patch.object(versioned_kb, 'activate', return_value=SimpleNamespace(version='v2')) as activate, \
                patch.object(store, 'record_event') as event:
            app = AppTest.from_string("from support import developer\ndeveloper.versions_panel()").run()
            next(field for field in app.text_input
                 if field.label == 'Complete version to activate or roll back to').set_value('v2')
            next(button for button in app.button if button.label == 'Activate complete bundle').click().run()
            self.assertFalse(app.exception)
            activate.assert_called_once_with('v2')
            event.assert_called_once_with('Knowledge', 'activate_bundle', detail='v2')


if __name__ == '__main__':
    unittest.main()
