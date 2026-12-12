import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from session_key import load_secret

class SessionKeyTests(unittest.TestCase):
    def test_persistent_private_key(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'contacts.db'
            key = load_secret(db)
            self.assertEqual(len(key), 64)
            self.assertEqual(key, load_secret(db))
            self.assertEqual(Path(str(db)+'.session-key').stat().st_mode & 0o777, 0o600)

    def test_concurrent_start(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'contacts.db'
            with ThreadPoolExecutor(max_workers=8) as pool:
                keys = list(pool.map(load_secret, [db]*16))
            self.assertEqual(len(set(keys)), 1)

    def test_public_key_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'contacts.db'
            load_secret(db)
            Path(str(db)+'.session-key').chmod(0o644)
            with self.assertRaises(RuntimeError):
                load_secret(db)

    def test_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / 'contacts.db'
            target = Path(directory) / 'other'
            target.write_text('a'*64)
            Path(str(db)+'.session-key').symlink_to(target)
            with self.assertRaises(OSError):
                load_secret(db)
