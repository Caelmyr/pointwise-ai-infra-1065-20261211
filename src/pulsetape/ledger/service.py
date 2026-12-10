"""Own database lifetime, transactional boundaries, and portable backups."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from .records import Records
from .schema import initialize


class Database:
    def __init__(self, path):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, isolation_level=None, timeout=5.0)
        try:
            self.conn.execute('PRAGMA foreign_keys=ON')
            if self.path != ':memory:':
                self.conn.execute('PRAGMA journal_mode=WAL')
            with self.batch(mutate=True):
                initialize(self.conn)
        except BaseException:
            self.conn.close()
            raise

    @contextmanager
    def batch(self, mutate=False):
        self.conn.execute('BEGIN IMMEDIATE' if mutate else 'BEGIN')
        try:
            yield Records(self.conn)
            self.conn.commit()
        except BaseException:
            self.conn.rollback()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.conn.close()

    def inspect(self):
        with self.batch() as state:
            check = [row[0] for row in self.conn.execute('PRAGMA quick_check')]
            violations = list(self.conn.execute('PRAGMA foreign_key_check'))
            return {'ok': check == ['ok'] and not violations, 'integrity': check,
                    'foreign_key_errors': len(violations), 'counts': state.counts()}

    def clone(self, target):
        if self.conn.in_transaction:
            raise ValueError('snapshot cannot run in an active transaction')
        if self.path != ':memory:' and Path(self.path).resolve() == Path(target).resolve():
            raise ValueError('snapshot cannot overwrite its source')
        clone = sqlite3.connect(target)
        try:
            self.conn.backup(clone)
        finally:
            clone.close()
        return {'snapshot': str(target)}
