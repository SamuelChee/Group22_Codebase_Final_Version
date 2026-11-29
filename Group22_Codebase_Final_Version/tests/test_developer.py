import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import content, store
from support.retrieval import search


class DeveloperTests(unittest.TestCase):
    def setUp(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.temp.name) / 'developer.db'), 'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false'})
        self.env.start()
        store.initialize()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_editorial_changes_survive_restart(self):
        aid = content.save_announcement('Remote working update', 'Use the approved VPN client.', True)
        self.assertIn(aid, [r['id'] for r in content.list_announcements()])
        content.save_announcement('Remote working update', 'Draft revision', False, aid)
        seed = content.list_articles()[0]
        content.save_article(seed['title'], seed['summary'], 'A revised company procedure.', seed['topic'],
                             published=False, recommended=True, article_id=seed['id'])
        store.initialize()
        self.assertNotIn(aid, [r['id'] for r in content.list_announcements()])
        all_articles = content.list_articles(include_unpublished=True)
        revised = next(r for r in all_articles if r['id'] == seed['id'])
        self.assertEqual(revised['body'], 'A revised company procedure.')
        self.assertNotIn(seed['id'], [r['id'] for r in content.promoted_articles('recommended')])

    def test_visibility_publication_and_promotions(self):
        internal = content.save_article('Private recovery procedure', '', 'zxprivatekey recovery workflow', visibility='internal', recommended=True)
        public = content.save_article('Public recovery guidance', '', 'zxpublickey recovery overview', visibility='public', featured=True)
        content.save_article('Unpublished recovery', '', 'zxsecretDraft recovery', visibility='public', published=False, recommended=True)
        self.assertEqual(search('zxprivatekey', audience='public'), [])
        self.assertEqual(search('zxsecretDraft', audience='internal'), [])
        self.assertEqual(search('zxprivatekey')[0]['visibility'], 'internal')
        self.assertEqual(search('zxpublickey', audience='public')[0]['visibility'], 'public')
        self.assertIn(internal, [r['id'] for r in content.promoted_articles('recommended')])
        self.assertIn(public, [r['id'] for r in content.promoted_articles('featured')])
        # Runtime logs do not copy search text or article bodies.
        self.assertFalse(any('zxprivatekey' in r['detail'] for r in store.recent_events()))
        with self.assertRaises(ValueError):
            search('anything', audience='administrator')

    def test_mcp_reads_new_and_revised_knowledge(self):
        from support.assistant import client_for
        kid = content.save_article('Docking station fix', 'Dock guidance', 'zxdockingcase: reconnect the approved dock.', recommended=True)
        async def lookup():
            async with client_for('emp-alex') as client:
                result = await client.call_tool('search_knowledge_base', {'query': 'zxdockingcase'})
                return result.data
        first = asyncio.run(lookup())
        self.assertIn('reconnect the approved dock', str(first))
        content.save_article('Docking station fix', '', 'zxdockingcase: contact IT for a replacement cable.', article_id=kid)
        second = asyncio.run(lookup())
        self.assertIn('replacement cable', str(second))
        self.assertNotIn('reconnect the approved dock', str(second))
        content.save_article('Docking station fix', '', 'zxdockingcase: draft only.', published=False, article_id=kid)
        self.assertEqual(asyncio.run(lookup()), [])

    def test_component_checks_and_activity(self):
        from support.diagnostics import check_components
        with patch('support.diagnostics.model_inventory', return_value=[{'name': os.getenv('SUPPORT_MODEL', 'gemma4:latest')} ]):
            rows = check_components('emp-alex')
        statuses = {r['component']: r['status'] for r in rows}
        self.assertEqual(statuses['SQLite database'], 'healthy')
        self.assertEqual(statuses['MCP server'], 'healthy')
        self.assertEqual(statuses['Ollama / chat model'], 'healthy')
        self.assertEqual(statuses['LangSmith'], 'disabled')
        self.assertNotIn('Langfuse', statuses)
        self.assertEqual(statuses['RAG retrieval'], 'healthy')
        self.assertTrue(any(r['component'] == 'MCP' for r in store.recent_events()))


if __name__ == '__main__':
    unittest.main()
