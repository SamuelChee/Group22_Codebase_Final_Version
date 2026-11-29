import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from scripts import ingest_synthetic_corpus as corpus
from scripts import update_synthetic_corpus as updater
from support import content, rag, retrieval, store


class CorpusUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'corpus' / 'documents'
        self.source.mkdir(parents=True)
        self.database = self.root / 'isolated.db'
        self.manifest = self.root / 'corpus' / 'manifest.json'
        self.chunks = self.root / 'corpus' / 'chunks.jsonl'
        self.backup = self.root / 'backup'
        self.original_source = store.ROOT / 'corpus' / 'v1' / 'documents'
        self.old_names = set()
        for topic in corpus.TOPICS:
            paths = sorted(self.original_source.glob(topic + '_*.md'))
            if len(paths) < 3:
                raise AssertionError('Expected at least three synthetic documents per topic.')
            self.old_names.update(path.name for path in paths[:3])
        for name in self.old_names:
            shutil.copyfile(self.original_source / name, self.source / name)
        environment = patch.dict(os.environ, {
            'PYTHON_DOTENV_DISABLED': '1',
            'MODEL_CONFIG_SOURCE': 'sqlite',
            'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false',
        })
        environment.start()
        self.addCleanup(environment.stop)
        model = patch.object(corpus, '_verify_embedding_model')
        model.start()
        self.addCleanup(model.stop)
        tokens = patch.object(corpus, '_token_count', return_value=400)
        tokens.start()
        self.addCleanup(tokens.stop)
        corpus.ingest(self.source, self.database, self.manifest, self.chunks)
        for path in self.original_source.glob('*.md'):
            if path.name not in self.old_names:
                shutil.copyfile(path, self.source / path.name)

    def update(self):
        return updater.update(self.source, self.database, self.manifest, self.chunks, self.backup, 30)

    def test_expansion_preserves_tickets_and_unpublished_content(self):
        with patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'MODEL_CONFIG_SOURCE': 'sqlite'}):
            draft = store.prepare_draft('emp-alex', 'vpn', 'Test request', 'Synthetic symptoms')
            ticket = store.create_support_ticket('emp-alex', draft['id'], draft['id'])['ticket']
            article = content.save_article('Unpublished note', '', 'Synthetic note', published=False)
        result = self.update()
        self.assertEqual(result['document_count'], 30)
        self.assertEqual(result['chunk_count'], 30)
        self.assertTrue((self.backup / 'manifest.json').is_file())
        self.assertTrue((self.backup / 'chunks.jsonl').is_file())
        exported = [json.loads(line) for line in self.chunks.read_text(encoding='utf-8').splitlines()]
        with patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'MODEL_CONFIG_SOURCE': 'sqlite'}):
            store.initialize()
            articles = content.list_articles()
            settings = rag.get_settings()
            actual = retrieval._chunks(articles, settings)
            self.assertEqual(store.list_tickets()[0]['id'], ticket['id'])
            self.assertTrue(any(item['id'] == article for item in content.list_articles(include_unpublished=True)))
        self.assertEqual(len(articles), 30)
        self.assertEqual(sorted((item['doc_id'], item['chunk_index'], item['text']) for item in actual),
                         sorted((item['doc_id'], item['chunk_index'], item['text']) for item in exported))

    def test_changed_existing_record_blocks_update(self):
        old_manifest = self.manifest.read_bytes()
        old_chunks = self.chunks.read_bytes()
        with closing(sqlite3.connect(self.database)) as db:
            doc_id = db.execute("SELECT id FROM knowledge WHERE published=1 LIMIT 1").fetchone()[0]
            db.execute('UPDATE knowledge SET body=? WHERE id=?', ('A user-edited record', doc_id))
            db.commit()
        with self.assertRaisesRegex(ValueError, 'record changed'):
            self.update()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT body FROM knowledge WHERE id=?', (doc_id,)).fetchone()[0],
                             'A user-edited record')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM knowledge WHERE published=1').fetchone()[0], 15)
        self.assertEqual(self.manifest.read_bytes(), old_manifest)
        self.assertEqual(self.chunks.read_bytes(), old_chunks)

    def test_changed_source_blocks_update_before_backup(self):
        path = self.source / sorted(self.old_names)[0]
        path.write_text(path.read_text(encoding='utf-8') + '\nA changed source.\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'existing document'):
            self.update()
        self.assertFalse(self.backup.exists())

    def test_manifest_replace_failure_rolls_back_database_and_chunks(self):
        old_manifest = self.manifest.read_bytes()
        old_chunks = self.chunks.read_bytes()
        real_replace = os.replace
        failed = False

        def fail_once(source, destination):
            nonlocal failed
            if Path(destination).resolve() == self.manifest.resolve() and not failed:
                failed = True
                raise OSError('synthetic manifest replacement failure')
            return real_replace(source, destination)

        with patch.object(updater.os, 'replace', side_effect=fail_once):
            with self.assertRaisesRegex(OSError, 'synthetic manifest replacement failure'):
                self.update()
        self.assertEqual(self.manifest.read_bytes(), old_manifest)
        self.assertEqual(self.chunks.read_bytes(), old_chunks)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM knowledge WHERE published=1').fetchone()[0], 15)
        self.assertEqual((self.backup / 'manifest.json').read_bytes(), old_manifest)

    def test_unrelated_published_record_blocks_update_without_deleting_it(self):
        with patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'MODEL_CONFIG_SOURCE': 'sqlite'}):
            article = content.save_article('Extra note', '', 'Synthetic extra', published=True)
        with self.assertRaisesRegex(ValueError, 'Published knowledge differs'):
            self.update()
        with patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'MODEL_CONFIG_SOURCE': 'sqlite'}):
            self.assertTrue(any(item['id'] == article for item in content.list_articles()))
            self.assertEqual(len(content.list_articles()), 16)

    def test_changed_chunking_settings_block_update(self):
        with closing(sqlite3.connect(self.database)) as db:
            db.execute("UPDATE rag_settings SET value='1000' WHERE key='chunk_size'")
            db.commit()
        with self.assertRaisesRegex(ValueError, 'chunking configuration changed'):
            self.update()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute("SELECT value FROM rag_settings WHERE key='chunk_size'").fetchone()[0], '1000')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM knowledge WHERE published=1').fetchone()[0], 15)

    def test_concurrent_chunk_edit_is_not_overwritten(self):
        original_prepare = corpus.prepare
        edited = b'user changed the chunk export'

        def prepare_then_edit(source):
            result = original_prepare(source)
            self.chunks.write_bytes(edited)
            return result

        with patch.object(corpus, 'prepare', side_effect=prepare_then_edit):
            with self.assertRaisesRegex(ValueError, 'changed during preparation'):
                self.update()
        self.assertEqual(self.chunks.read_bytes(), edited)
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM knowledge WHERE published=1').fetchone()[0], 15)

    def test_source_change_after_preparation_blocks_update(self):
        original_prepare = corpus.prepare
        path = self.source / sorted(self.old_names)[0]

        def prepare_then_edit(source):
            result = original_prepare(source)
            path.write_text(path.read_text(encoding='utf-8') + '\nChanged after preparation.\n', encoding='utf-8')
            return result

        with patch.object(corpus, 'prepare', side_effect=prepare_then_edit):
            with self.assertRaisesRegex(ValueError, 'source document changed'):
                self.update()
        with closing(sqlite3.connect(self.database)) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM knowledge WHERE published=1').fetchone()[0], 15)

    def test_default_database_is_never_an_update_target(self):
        with self.assertRaisesRegex(ValueError, 'default application database'):
            updater.update(self.source, store.ROOT / 'data' / 'support.db',
                           self.manifest, self.chunks, self.backup, 30)


if __name__ == '__main__':
    unittest.main()
