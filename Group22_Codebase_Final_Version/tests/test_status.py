"""Status page history derivation and rendering."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import status as status_data, store


def _temp_env(case, name):
    root = store.ROOT / 'artifacts' / 'test-runs'
    root.mkdir(parents=True, exist_ok=True)
    handle = tempfile.TemporaryDirectory(dir=root)
    case.addCleanup(handle.cleanup)
    env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(handle.name) / name),
                                  'RETRIEVAL_BACKEND': 'lexical',
                                  'LANGSMITH_TRACING': 'false'})
    env.start()
    case.addCleanup(env.stop)
    store.initialize()


class StatusHistoryTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'status.db')

    def test_all_operational_baseline(self):
        history = status_data.daily_history()
        self.assertEqual(set(history), set(store.SERVICES))
        self.assertEqual(history['vpn']['uptime'], 100.0)
        self.assertEqual(len(history['vpn']['days']), 90)
        self.assertEqual(status_data.overall()['level'], 'operational')

    def test_incident_marks_the_day_and_lowers_uptime(self):
        store.publish_status('vpn', 'major_outage', 'investigating', 'VPN outage', 'Auth failing.')
        history = status_data.daily_history()
        self.assertEqual(history['vpn']['days'][-1]['state'], 'major_outage')
        self.assertLess(history['vpn']['uptime'], 100.0)
        self.assertEqual(history['vpn']['incidents'], 1)
        self.assertEqual(history['email']['days'][-1]['state'], 'operational')
        overall = status_data.overall()
        self.assertEqual(overall['level'], 'major_outage')
        self.assertEqual(overall['latest'], 'Auth failing.')
        self.assertEqual([service['id'] for service in overall['affected']], ['vpn'])

    def test_resolved_incident_restores_overall_but_keeps_the_bad_day(self):
        store.publish_status('vpn', 'major_outage', 'investigating', 'VPN outage', 'Auth failing.')
        store.publish_status('vpn', 'operational', 'resolved', 'VPN outage', 'Recovered.')
        history = status_data.daily_history()
        self.assertEqual(history['vpn']['days'][-1]['state'], 'major_outage')
        self.assertLess(history['vpn']['uptime'], 100.0)
        self.assertEqual(status_data.overall()['level'], 'operational')

    def test_degraded_state(self):
        store.publish_status('email', 'degraded', 'monitoring', 'Mail delays', 'Queue backlog.')
        self.assertEqual(status_data.overall()['level'], 'degraded')


class StatusPageTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'status_page.db')

    def test_status_page_renders_banner_and_history(self):
        from streamlit.testing.v1 import AppTest
        from streamlit.navigation.page import calc_hash

        store.publish_status('vpn', 'degraded', 'monitoring', 'VPN slowdown', 'Latency elevated.')
        app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=60)
        next(field for field in app.text_input if field.label == 'Username').set_value('alex')
        next(button for button in app.button if button.label == 'Sign in').click().run(timeout=60)
        app._page_hash = calc_hash('status')
        app.run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        rendered = ' '.join(markdown.value for markdown in app.markdown)
        self.assertIn('System status', rendered)
        self.assertIn('Company VPN', rendered)
        self.assertIn('uptime', rendered)
        self.assertTrue(any(button.label == 'View history' for button in app.button))
        next(button for button in app.button if button.label == 'View history').click().run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any('VPN slowdown' in markdown.value for markdown in app.markdown))


if __name__ == '__main__':
    unittest.main()
