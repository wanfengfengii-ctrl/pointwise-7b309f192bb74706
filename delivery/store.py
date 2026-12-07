import sqlite3
from contextlib import closing, contextmanager


SCHEMA = '''
CREATE TABLE IF NOT EXISTS samples (
    sample_id TEXT PRIMARY KEY,
    wall_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS take_requests (
    request_id TEXT PRIMARY KEY,
    sample_id TEXT NOT NULL REFERENCES samples(sample_id),
    side TEXT NOT NULL CHECK (side IN ('left', 'right')),
    panel TEXT,
    UNIQUE (sample_id, side)
);
CREATE TABLE IF NOT EXISTS permit_outcomes (
    permit_id INTEGER PRIMARY KEY,
    outcome TEXT NOT NULL CHECK (outcome IN ('used', 'revoked')),
    request_id TEXT REFERENCES take_requests(request_id),
    CHECK ((outcome = 'used' AND request_id IS NOT NULL)
           OR (outcome = 'revoked' AND request_id IS NULL))
);
CREATE TABLE IF NOT EXISTS closings (
    sample_id TEXT PRIMARY KEY REFERENCES samples(sample_id),
    report TEXT NOT NULL
);
'''


def connect_delivery_store(path):
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def initialize_delivery_store(path):
    with closing(connect_delivery_store(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')


@contextmanager
def delivery_transaction(path):
    with closing(connect_delivery_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db
