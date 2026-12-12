"""SQLite schema and additive migration from CRMOS 2."""
import sqlite3
from contextlib import contextmanager

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS contacts(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, phone TEXT, email TEXT, address TEXT, notes TEXT, category TEXT DEFAULT 'General', created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS categories(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, name TEXT NOT NULL, color TEXT DEFAULT '#7295d0');
CREATE TABLE IF NOT EXISTS activities(id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE, kind TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS followups(id INTEGER PRIMARY KEY, contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE, body TEXT NOT NULL, due TEXT NOT NULL, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS login_attempts(bucket TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS crm_contacts_owner ON contacts(user_id,name);
CREATE INDEX IF NOT EXISTS crm_activity_contact ON activities(contact_id);
CREATE INDEX IF NOT EXISTS crm_followup_contact ON followups(contact_id);
'''

@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    with connect(path) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript(SCHEMA)
        columns = {r['name'] for r in db.execute('PRAGMA table_info(contacts)')}
        for name, declaration in [('organization', 'TEXT'), ('job_title', 'TEXT'), ('tags', 'TEXT'), ('favorite', 'INTEGER DEFAULT 0')]:
            if name not in columns:
                db.execute(f'ALTER TABLE contacts ADD COLUMN {name} {declaration}')
        db.execute('DELETE FROM categories WHERE NOT EXISTS (SELECT 1 FROM users WHERE users.id=categories.user_id)')
        db.execute('DELETE FROM categories WHERE id NOT IN (SELECT MIN(id) FROM categories GROUP BY user_id,name)')
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS crm_category_unique ON categories(user_id,name)')
        db.execute('PRAGMA user_version=3')


def defaults(db, uid):
    db.executemany('INSERT OR IGNORE INTO categories(user_id,name,color) VALUES(?,?,?)', [(uid,n,c) for n,c in [('General','#7295d0'),('Family','#b49ad9'),('Work','#73b8a4'),('Friends','#c7b183')]])
