import concurrent.futures
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import store
from support.identity import sign_in, get_profile, normalize_username, DEPARTMENTS


class IdentityTests(unittest.TestCase):
    def setUp(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=root)
        self.env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.tmp.name) / 'profiles.db')})
        self.env.start()
        store.initialize()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_profile_and_tickets_survive_restart(self):
        first = sign_in('kelvin.choi')
        self.assertIn(first['job_title'], DEPARTMENTS[first['department']])
        draft = store.prepare_draft(first['id'], 'email', 'Mail issue', 'Unable to send messages.')
        ticket = store.create_support_ticket(first['id'], draft['id'], draft['id'])['ticket']
        store.initialize()
        again = sign_in('  KELVIN.CHOI  ')
        for key in ('id', 'username', 'display_name', 'department', 'job_title', 'office', 'staff_id', 'email', 'created_at'):
            self.assertEqual(first[key], again[key])
        self.assertEqual(store.find_existing_ticket(again['id'])[0]['id'], ticket['id'])
        other = sign_in('another.person')
        self.assertNotEqual(first['id'], other['id'])
        self.assertEqual(store.find_existing_ticket(other['id']), [])
        self.assertEqual(sign_in('Alex')['id'], 'emp-alex')

    def test_concurrent_first_login_assigns_one_profile(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            profiles = list(pool.map(sign_in, ['same.user', 'SAME.USER', 'same.user ', 'Same.User', ' same.user']))
        self.assertEqual(len({r['id'] for r in profiles}), 1)
        self.assertEqual(len({r['staff_id'] for r in profiles}), 1)
        self.assertEqual(len({r['department'] for r in profiles}), 1)
        self.assertEqual(get_profile(profiles[0]['id'])['id'], profiles[0]['id'])

    def test_username_validation_and_normalization(self):
        for value in ('', '  ', '../escape', '<script>', 'x' * 65):
            with self.assertRaises(ValueError):
                sign_in(value)
        self.assertEqual(normalize_username('Ｋｅｌｖｉｎ')[1], 'kelvin')
        self.assertEqual(sign_in('Kelvin  Choi')['id'], sign_in('kelvin choi')['id'])
