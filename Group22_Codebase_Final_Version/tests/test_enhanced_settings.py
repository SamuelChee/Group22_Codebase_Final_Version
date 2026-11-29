import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from support import enhanced_settings as settings, store


class EnhancedSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.temp.name) / 'app.db'),
                                     'PYTHON_DOTENV_DISABLED': '1', 'ENHANCED_TOP_K': '5',
                                     'ENHANCED_RETRIEVER': 'hybrid', 'ENHANCED_CITATION_STYLE': 'inline'})
        env.start()
        self.addCleanup(env.stop)
        store.initialize()

    def test_environment_saved_precedence_reset_and_legacy_isolation(self):
        with patch.dict(os.environ, {'ENHANCED_TOP_K': '7'}):
            self.assertEqual(settings.get()['top_k'], 7)
            values = settings.defaults()
            values['top_k'] = 2
            values['citation_style'] = 'sources_only'
            settings.save(values)
            self.assertEqual(settings.get()['top_k'], 2)
            self.assertTrue(settings.get()['saved'])
            with store.connection() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM rag_settings').fetchone()[0], 0)
            settings.reset()
            self.assertEqual(settings.get()['top_k'], 7)
            self.assertFalse(settings.get()['saved'])

    def test_build_defaults_are_separate_validate_and_reset(self):
        with patch.dict(os.environ, {'ENHANCED_CHUNK_SIZE': '900', 'ENHANCED_CHUNK_OVERLAP': '90'}):
            self.assertEqual(settings.chunking()['chunk_size'], 900)
            settings.save_chunking(600, 60)
            self.assertEqual(settings.chunking()['chunk_size'], 600)
            self.assertTrue(settings.chunking()['saved'])
            self.assertEqual(settings.get()['top_k'], 5)
            settings.reset_chunking()
            self.assertEqual(settings.chunking()['chunk_size'], 900)
        for size, overlap in ((199, 0), (800, 601), (400, 400), (True, 0)):
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                settings.save_chunking(size, overlap)

    def test_chunking_ui_changes_requested_defaults_only(self):
        app = AppTest.from_string(
            "from support import developer\n"
            "developer.chunking_settings_panel()\n").run()
        app.number_input[0].set_value(600)
        app.number_input[1].set_value(60)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertEqual(settings.chunking()['chunk_size'], 600)
        next(button for button in app.button if button.label == 'Reset chunking defaults to environment').click().run()
        self.assertFalse(app.exception)
        self.assertFalse(settings.chunking()['saved'])

    def test_rechunk_ui_passes_explicit_values_and_never_activates(self):
        from support import developer, validated_chat, versioned_kb
        with patch.object(validated_chat, 'available', return_value=True), \
                patch.object(developer, 'enhanced_bundle_summary'), \
                patch.object(versioned_kb, 'resolve_active', return_value=None), \
                patch.object(versioned_kb, 'rechunk', return_value=Mock(version='v4')) as rebuild, \
                patch.object(versioned_kb, 'activate') as activate:
            app = AppTest.from_string(
                "from support import developer\n"
                "developer.versions_panel()\n").run()
            self.assertFalse(app.exception)
            for item in app.text_input:
                if item.label == 'New bundle version':
                    item.set_value('v4')
                elif item.label == 'Rechunk smoke query':
                    item.set_value('Actual fixture query')
                elif item.label == 'Expected new top-three chunk ID':
                    item.set_value('fixture:0000')
            next(item for item in app.number_input if item.label == 'New chunk size (characters)').set_value(900)
            next(item for item in app.button if item.label == 'Rechunk and build new bundle').click().run()
            self.assertFalse(app.exception)
        rebuild.assert_called_once_with('v3', 'v4', chunk_size=900, chunk_overlap=100,
                                        smoke_query='Actual fixture query', expected_chunk='fixture:0000')
        activate.assert_not_called()

    def test_invalid_environment_and_saved_values_are_explicit(self):
        for value in ('0', '11', 'bad'):
            with patch.dict(os.environ, {'ENHANCED_TOP_K': value}), self.assertRaises(ValueError):
                settings.get()
        with store.connection() as db:
            db.execute("INSERT INTO enhanced_settings VALUES ('retriever', 'lexical')")
        with self.assertRaises(ValueError):
            settings.get()

    def test_settings_ui_saves_and_resets_enhanced_without_legacy_changes(self):
        app = AppTest.from_string(
            "from support import developer\n"
            "developer.enhanced_settings_panel()\n").run()
        self.assertFalse(app.exception)
        app.number_input[0].set_value(2)
        next(button for button in app.button if button.label == 'Save Enhanced settings').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(settings.get()['top_k'], 2)
        next(button for button in app.button if button.label == 'Reset Enhanced to environment defaults').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(settings.get()['top_k'], 5)

    def test_active_bundle_summary_reports_verified_bundle_parameters(self):
        from support import developer, versioned_kb
        import json
        directory = Path(self.temp.name) / 'bundle'
        directory.mkdir()
        (directory / 'manifest.json').write_text(json.dumps({
            'chunk_count': 128, 'chunker': {'size_chars': 800, 'overlap_chars': 100},
            'embedding': {'model': 'qwen3-embedding:0.6b'}, 'retrieval_configuration': {'rrf_constant': 60}
        }), encoding='utf-8')
        with patch.object(versioned_kb, 'resolve_active',
                          return_value=Mock(version='v3', directory=directory)):
            app = AppTest.from_string(
                "from support import developer\n"
                "developer.enhanced_bundle_summary()\n").run()
        self.assertFalse(app.exception)
        displayed = json.loads(app.json[0].value)
        self.assertEqual(displayed['version'], 'v3')
        self.assertEqual(displayed['chunk_count'], 128)
        self.assertEqual(displayed['chunking']['size_chars'], 800)
        self.assertEqual(displayed['chunking']['overlap_chars'], 100)

    def test_inspector_uses_effective_top_k_and_budget_without_generation(self):
        from support import developer, validated_chat, versioned_kb
        from tests.test_validated_chat import fixture_bundle
        values = settings.defaults()
        values.update(top_k=2, max_context_chars=1000)
        settings.save(values)
        with patch.object(validated_chat, 'available', return_value=True), \
                patch.object(versioned_kb, 'resolve_active', return_value=None), \
                patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()) as retrieve:
            app = AppTest.from_string(
                "from support import developer\n"
                "developer.enhanced_inspection_panel()\n").run()
            app.text_input[0].set_value('Synthetic query')
            app.button[0].click().run()
        self.assertFalse(app.exception)
        retrieve.assert_called_once_with('Synthetic query', 'hybrid', bundle=None, top_k=2)
        recorded = app.session_state['enhanced_inspection']
        self.assertEqual(recorded['runtime_settings']['max_context_chars'], 1000)
