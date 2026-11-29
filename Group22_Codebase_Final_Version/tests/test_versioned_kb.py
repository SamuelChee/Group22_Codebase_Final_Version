import asyncio
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from streamlit.navigation.page import calc_hash
from streamlit.testing.v1 import AppTest

from scripts import ingest_synthetic_corpus as corpus
from scripts.prepare_v2_policy_demo import OLD, NEW
from support import dense_v1, model_settings, store, validated_chat, versioned_kb as kb


class Embeddings:
    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        return [float(x + 1) for x in hashlib.sha256(text.strip().encode()).digest()[:8]]


class VersionedBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.template = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.template.cleanup)
        cls.base = Path(cls.template.name)
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, {'PYTHON_DOTENV_DISABLED': '1',
                'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false'}))
            stack.enter_context(patch.object(corpus, '_verify_embedding_model'))
            stack.enter_context(patch.object(corpus, '_token_count', return_value=400))
            stack.enter_context(patch.object(dense_v1, '_verify_embedding_digest'))
            stack.enter_context(patch.object(dense_v1, 'LocalOllamaEmbeddings', return_value=Embeddings()))
            for version in ('v1', 'v2'):
                source = cls.base / 'sources' / version
                shutil.copytree(store.ROOT / 'corpus' / 'v1' / 'documents', source / 'documents')
                if version == 'v2':
                    path = source / 'documents' / 'vpn_connect.md'
                    path.write_bytes(path.read_bytes().replace(OLD.encode(), NEW.encode()))
                database = cls.base / (version + '.sqlite3')
                corpus.ingest(source / 'documents', database, source / 'manifest.json',
                              source / 'chunks.jsonl', version=version)
                query = (source / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
                kb.build(source, database, root=cls.base / 'bundles',
                         smoke_query=query, expected_chunk=kb.SMOKE_CHUNK)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.root = self.path / 'bundles'
        shutil.copytree(self.base / 'bundles', self.root)
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(kb, 'ROOT', self.root))
        stack.enter_context(patch.object(dense_v1, '_verify_embedding_digest'))
        stack.enter_context(patch.object(dense_v1, 'LocalOllamaEmbeddings', return_value=Embeddings()))
        stack.enter_context(patch.dict(os.environ, {'PYTHON_DOTENV_DISABLED': '1',
            'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false',
            'RETRIEVAL_BACKEND': 'lexical', 'SMARTIT_UI_MODE': 'development',
            'SUPPORT_DB': str(self.path / 'application.sqlite3')}))

    def test_build_activation_new_requests_and_rollback(self):
        self.assertIsNone(kb.resolve_active(required=False))
        old = kb.activate('v1')
        self.assertEqual(kb.resolve_active(), old)
        current = kb.activate('v2')
        self.assertEqual(kb.resolve_active(), current)
        for bundle in (old, current):
            query = (bundle.corpus / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
            for retriever in ('dense', 'hybrid', 'bm25'):
                snapshot, rows = kb.search(bundle, query, retriever)
                self.assertEqual(rows[0]['chunk_id'], kb.SMOKE_CHUNK)
                self.assertTrue(all(row['corpus_version'] == bundle.version for row in rows))
                self.assertTrue(all(row['corpus_hash'] == snapshot['corpus_hash'] for row in rows))
        self.assertNotEqual(json.loads((old.directory / 'manifest.json').read_text())['corpus_hash'],
                            json.loads((current.directory / 'manifest.json').read_text())['corpus_hash'])
        kb.activate('v1')
        self.assertEqual(kb.resolve_active(), old)
        self.assertTrue(current.directory.is_dir())

    def test_rechunk_builds_new_indexes_without_activation_and_retains_documents(self):
        old = kb.activate('v2')
        pointer = (self.root / kb.POINTER).read_bytes()
        source_manifest = json.loads((old.corpus / 'manifest.json').read_text())
        doc = next(item for item in source_manifest['documents'] if item['doc_id'] == 'SYN-vpn_connect')
        from support import rag
        query = rag.split_text((old.corpus / doc['source_uri']).read_text(encoding='utf-8'), 2000, 100)[0]
        new = kb.rechunk('v2', 'v3', root=self.root, chunk_size=2000, chunk_overlap=100,
                         smoke_query=query, expected_chunk=kb.SMOKE_CHUNK)
        self.assertEqual((self.root / kb.POINTER).read_bytes(), pointer)
        manifest = json.loads((new.corpus / 'manifest.json').read_text())
        self.assertEqual(manifest['chunking']['size_chars'], 2000)
        self.assertEqual(manifest['chunking']['overlap_chars'], 100)
        for original, copied in zip(source_manifest['documents'], manifest['documents']):
            self.assertEqual(original['content_hash'], copied['content_hash'])
            self.assertEqual((old.corpus / original['source_uri']).read_bytes(),
                             (new.corpus / copied['source_uri']).read_bytes())
        kb.activate('v3')
        self.assertEqual(kb.resolve_active().version, 'v3')
        kb.activate('v2')
        self.assertEqual(kb.resolve_active(), old)
        with self.assertRaises(FileExistsError):
            kb.rechunk('v2', 'v3', root=self.root, chunk_size=2000, chunk_overlap=100,
                       smoke_query=query, expected_chunk=kb.SMOKE_CHUNK)

    def test_rechunk_failure_never_changes_pointer_or_publishes_bundle(self):
        kb.activate('v2')
        pointer = (self.root / kb.POINTER).read_bytes()
        with self.assertRaises(ValueError):
            kb.rechunk('v2', 'v3', chunk_size=800, chunk_overlap=800,
                       smoke_query=kb.SMOKE_QUERY, expected_chunk=kb.SMOKE_CHUNK)
        with patch.object(dense_v1, '_verify_embedding_digest', side_effect=ValueError('synthetic failure')):
            with self.assertLogs('support.versioned_kb', 'ERROR'), self.assertRaises(ValueError):
                kb.rechunk('v2', 'v3', chunk_size=2000, chunk_overlap=100,
                           smoke_query=kb.SMOKE_QUERY, expected_chunk=kb.SMOKE_CHUNK)
        self.assertEqual((self.root / kb.POINTER).read_bytes(), pointer)
        self.assertFalse((self.root / 'v3').exists())

    def test_failed_build_preserves_pointer_and_never_publishes_partial(self):
        kb.activate('v1')
        before = (self.root / kb.POINTER).read_bytes()
        root = self.path / 'failed'
        shutil.copytree(self.root / 'v1', root / 'v1')
        kb.activate('v1', root=root)
        with patch.object(dense_v1, '_verify_embedding_digest', side_effect=ValueError('synthetic build failure')):
            with self.assertLogs('support.versioned_kb', level='ERROR'):
                with self.assertRaisesRegex(ValueError, 'synthetic build failure'):
                    kb.build(self.base / 'sources' / 'v2', self.base / 'v2.sqlite3', root=root,
                             smoke_query=kb.SMOKE_QUERY, expected_chunk=kb.SMOKE_CHUNK)
        self.assertFalse((root / 'v2').exists())
        self.assertEqual((root / kb.POINTER).read_bytes(), before)
        self.assertEqual(kb.resolve_active(root=root).version, 'v1')
        self.assertTrue(list(root.glob('.building-v2-*')))
        self.assertFalse((root / '.writer.lock').exists())

    def test_smoke_failure_does_not_publish_or_activate(self):
        root = self.path / 'smoke-failed'
        shutil.copytree(self.root / 'v1', root / 'v1')
        kb.activate('v1', root=root)
        before = (root / kb.POINTER).read_bytes()
        with patch.object(kb.bm25_v1, 'search', return_value=[]), \
                self.assertLogs('support.versioned_kb', level='ERROR'):
            with self.assertRaisesRegex(ValueError, 'smoke check'):
                kb.build(self.base / 'sources' / 'v2', self.base / 'v2.sqlite3', root=root,
                         smoke_query=(self.base / 'sources' / 'v2' / 'documents' / 'vpn_connect.md').read_text(),
                         expected_chunk=kb.SMOKE_CHUNK)
        self.assertEqual((root / kb.POINTER).read_bytes(), before)
        self.assertFalse((root / 'v2').exists())

    def test_final_verification_failure_never_publishes_candidate(self):
        root = self.path / 'final-check-failed'
        shutil.copytree(self.root / 'v1', root / 'v1')
        kb.activate('v1', root=root)
        before = (root / kb.POINTER).read_bytes()
        query = (self.base / 'sources' / 'v2' / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
        with patch.object(kb, '_validate_bundle', side_effect=ValueError('synthetic final verification failure')), \
                self.assertLogs('support.versioned_kb', level='ERROR'):
            with self.assertRaisesRegex(ValueError, 'final verification failure'):
                kb.build(self.base / 'sources' / 'v2', self.base / 'v2.sqlite3', root=root,
                         smoke_query=query, expected_chunk=kb.SMOKE_CHUNK)
        self.assertFalse((root / 'v2').exists())
        self.assertEqual((root / kb.POINTER).read_bytes(), before)
        self.assertEqual(kb.resolve_active(root=root).version, 'v1')

    def test_activation_failure_and_writer_lock_preserve_old_pointer(self):
        kb.activate('v1')
        before = (self.root / kb.POINTER).read_bytes()
        with patch.object(kb.os, 'replace', side_effect=OSError('synthetic replace failure')):
            with self.assertRaises(OSError):
                kb.activate('v2')
        self.assertEqual((self.root / kb.POINTER).read_bytes(), before)
        self.assertFalse(list(self.root.glob('.active-*')))
        (self.root / '.writer.lock').write_text('test writer')
        with self.assertRaises(FileExistsError):
            kb.activate('v2')
        self.assertEqual((self.root / kb.POINTER).read_bytes(), before)
        (self.root / '.writer.lock').unlink()

    def test_corruption_missing_index_and_mixed_branch_fail_closed(self):
        kb.activate('v1')
        before = (self.root / kb.POINTER).read_bytes()
        index = self.root / 'v2' / 'bm25_index' / kb.bm25_v1.INDEX_FILE
        index.write_text('{}')
        with self.assertRaises(ValueError):
            kb.activate('v2')
        self.assertEqual((self.root / kb.POINTER).read_bytes(), before)
        bundle = kb.resolve_active()
        marker = bundle.dense / dense_v1.MARKER
        marker.unlink()
        with patch.object(dense_v1.LocalOllamaEmbeddings, 'embed_documents') as embed:
            with self.assertRaises(ValueError):
                kb.search(bundle, 'synthetic', 'hybrid')
            embed.assert_not_called()
        self.assertFalse(marker.exists())

    def test_pinned_request_survives_mid_retrieval_activation(self):
        old = kb.activate('v1')
        original_search = dense_v1.search
        called = []

        def switching_search(*args, **kwargs):
            if not called:
                called.append(kb.activate('v2'))
            return original_search(*args, **kwargs)

        query = (old.corpus / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
        with patch.object(dense_v1, 'search', side_effect=switching_search):
            snapshot, rows = kb.search(old, query, 'hybrid')
        self.assertEqual(kb.resolve_active().version, 'v2')
        self.assertEqual(snapshot['corpus_version'], 'v1')
        self.assertTrue(all(row['corpus_version'] == 'v1' for row in rows))

    def test_mixed_version_branch_is_rejected(self):
        old = kb.activate('v1')
        original = kb.bm25_v1._search_snapshot

        def mixed(*args, **kwargs):
            rows = original(*args, **kwargs)
            for row in rows:
                row['corpus_version'] = 'v2'
            return rows

        query = (old.corpus / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
        with patch.object(kb.bm25_v1, '_search_snapshot', side_effect=mixed):
            with self.assertRaisesRegex(ValueError, 'pinned corpus snapshot'):
                kb.search(old, query, 'hybrid')

    def test_existing_version_is_not_overwritten_and_built_copy_is_independent(self):
        bundle = kb.activate('v1')
        manifest = (bundle.directory / 'manifest.json').read_bytes()
        with self.assertRaises(FileExistsError):
            kb.build(self.base / 'sources' / 'v1', self.base / 'v1.sqlite3',
                     smoke_query=kb.SMOKE_QUERY, expected_chunk=kb.SMOKE_CHUNK)
        self.assertEqual((bundle.directory / 'manifest.json').read_bytes(), manifest)
        self.assertEqual(kb.resolve_active(), bundle)
        with self.assertRaises(ValueError):
            kb.build(self.base / 'sources' / 'v1', store.ROOT / 'data' / 'support.db',
                     smoke_query=kb.SMOKE_QUERY, expected_chunk=kb.SMOKE_CHUNK)

    def test_bad_pointer_cannot_silently_fall_back_and_paths_are_bounded(self):
        self.root.mkdir(exist_ok=True)
        (self.root / kb.POINTER).write_text('{"schema_version":1,"version":"../outside","manifest_hash":"fake"}')
        with self.assertRaises(ValueError):
            kb.resolve_active(required=False)
        for version in ('../v1', 'v0', 'V1', ''):
            with self.assertRaises(ValueError):
                kb.open_bundle(version)
        for root in (store.ROOT, store.ROOT / 'corpus', store.ROOT / 'data' / 'chroma'):
            with self.assertRaises(ValueError):
                kb.resolve_active(root=root)

    def test_versioned_article_never_opens_mutable_application_knowledge(self):
        old = kb.activate('v1')
        kb.activate('v2')
        _, text = kb.article(old, 'vpn_connect.md')
        self.assertIn(OLD, text)
        self.assertNotIn('Contoso-Demo-VPN-v2', text)
        _, text = kb.article(kb.resolve_active(), 'vpn_connect.md')
        self.assertIn(NEW, text)
        with self.assertRaises(ValueError):
            kb.article(old, '../manifest.json')

    def test_chat_pins_once_and_new_turn_gets_new_bundle_without_answer_cache(self):
        database = self.path / 'application.sqlite3'
        store.initialize()
        model_settings.save_chat('openai', 'deepseek-flash', 'https://example.test/v1',
                                 'synthetic-only', provider_display_name='Synthetic operator')
        kb.activate('v1')
        model = Mock()
        model.bind.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps({
            'status': 'answer', 'answer': 'Synthetic answer [E1].', 'evidence_ids': ['E1']})))
        query = (self.root / 'v1' / 'corpus' / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
        original = validated_chat.retrieve

        def switching_retrieve(*args, **kwargs):
            kb.activate('v2')
            return original(*args, **kwargs)

        with patch.object(validated_chat, 'DATABASE', database), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            with patch.object(validated_chat, 'retrieve', side_effect=switching_retrieve), \
                    patch.object(kb, 'resolve_active', wraps=kb.resolve_active) as resolve:
                first = asyncio.run(validated_chat._turn(query, 'hybrid', lambda phase: None))
                resolve.assert_called_once_with(required=False)
            second = asyncio.run(validated_chat._turn(query, 'hybrid', lambda phase: None))
        self.assertEqual(first['corpus_version'], 'v1')
        self.assertEqual(first['bundle_version'], 'v1')
        self.assertEqual(second['corpus_version'], 'v2')
        self.assertEqual(second['bundle_version'], 'v2')
        self.assertEqual(model.ainvoke.await_count, 2)
        for call, version in zip(model.ainvoke.call_args_list, ('v1', 'v2')):
            payload = json.loads(call.args[0][1]['content'])
            self.assertEqual(payload['corpus_version'], version)
            self.assertTrue(all(p['corpus_version'] == version for p in payload['passages']))

    def test_developer_activation_and_inspection_and_article_route(self):
        from support import developer
        database = self.path / 'application.sqlite3'
        with patch.object(validated_chat, 'DATABASE', database), patch.object(developer, 'T04_DATABASE', database):
            app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
            next(x for x in app.text_input if x.label == 'Username').set_value('alex')
            next(x for x in app.button if x.label == 'Sign in').click().run(timeout=45)
            app._page_hash = calc_hash('developer')
            app.run(timeout=45)
            next(x for x in app.button_group if x.label == 'Workspace').set_value('Knowledge versions').run(timeout=45)
            next(x for x in app.button if x.label == 'Activate complete bundle').click().run(timeout=45)
            self.assertEqual(kb.resolve_active().version, 'v1')
            next(x for x in app.text_input if x.label == 'Complete version to activate or roll back to').set_value('v2')
            next(x for x in app.button if x.label == 'Activate complete bundle').click().run(timeout=45)
            self.assertEqual(kb.resolve_active().version, 'v2')
            query = (self.root / 'v2' / 'corpus' / 'documents' / 'vpn_connect.md').read_text(encoding='utf-8')
            next(x for x in app.text_input if x.label == 'Active-bundle query').set_value(query)
            next(x for x in app.button if x.label == 'Inspect active bundle').click().run(timeout=45)
            self.assertTrue(any('version v2' in x.value for x in app.caption))
            self.assertTrue(any('Contoso-Demo-VPN-v2' in x.value for x in app.text))
            app.query_params.update(article='vpn_connect.md', version='v1')
            app._page_hash = calc_hash('knowledge')
            app.run(timeout=45)
            self.assertEqual(len(app.exception), 0)
            self.assertTrue(any(OLD in x.value for x in app.markdown))
            self.assertFalse(any(NEW in x.value for x in app.markdown))
