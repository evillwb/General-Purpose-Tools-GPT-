import time
from contextlib import closing, contextmanager


@contextmanager
def inbox(store):
    with closing(store._connect()) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS inbox(id TEXT PRIMARY KEY,text TEXT,name TEXT,data BLOB,created REAL,expires REAL)"
        )
        db.execute("DELETE FROM inbox WHERE expires<=?", (time.time(),))
        yield db


def cleanup(store):
    with inbox(store):
        pass
