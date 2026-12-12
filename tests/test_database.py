import tempfile
import unittest
from pathlib import Path
from database import connect, initialize, defaults

class DatabaseTests(unittest.TestCase):
    def test_schema_and_cascade(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'test.db'
            initialize(path)
            initialize(path)
            with connect(path) as db:
                uid=db.execute("INSERT INTO users(username,password_hash) VALUES('test','hash')").lastrowid
                defaults(db,uid)
                defaults(db,uid)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM categories').fetchone()[0],4)
                cid=db.execute('INSERT INTO contacts(user_id,name) VALUES(?,?)',(uid,'Example')).lastrowid
                db.execute('INSERT INTO activities(contact_id,kind,body) VALUES(?,?,?)',(cid,'Note','Test'))
                db.execute('DELETE FROM contacts WHERE id=?',(cid,))
                self.assertEqual(db.execute('SELECT COUNT(*) FROM activities').fetchone()[0],0)
