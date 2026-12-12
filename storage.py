"""One transaction per operation, with row locks for concurrent OAuth callbacks."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def transaction(local_path, write=False):
    url = os.getenv("DATABASE_URL")
    if url:
        import psycopg

        with psycopg.connect(url, connect_timeout=5) as db:
            if write:
                db.execute("SELECT pg_advisory_xact_lock(736831992)")
            yield lambda sql, args=(): db.execute(sql.replace("?", "%s"), args)
        return
    if os.getenv("VERCEL"):
        raise RuntimeError("Set DATABASE_URL for Vercel")
    db = sqlite3.connect(Path(local_path))
    try:
        with db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db.execute
    finally:
        db.close()


def lock_row():
    return " FOR UPDATE" if os.getenv("DATABASE_URL") else ""
