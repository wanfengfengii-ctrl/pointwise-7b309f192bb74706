import sqlite3
from contextlib import closing, contextmanager


SCHEMA = '''
CREATE TABLE IF NOT EXISTS walls (
    wall_id TEXT PRIMARY KEY,
    grid TEXT NOT NULL,
    seam_start INTEGER NOT NULL,
    seam_end INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS proofs (
    proof_id INTEGER PRIMARY KEY,
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    base_id TEXT NOT NULL,
    edits TEXT NOT NULL,
    preview TEXT NOT NULL,
    UNIQUE (wall_id, base_id, edits)
);
CREATE TABLE IF NOT EXISTS editions (
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    edition_id TEXT NOT NULL,
    number INTEGER NOT NULL CHECK (number >= 0),
    base_id TEXT NOT NULL,
    grid TEXT NOT NULL,
    sources TEXT NOT NULL,
    PRIMARY KEY (wall_id, edition_id),
    UNIQUE (wall_id, number)
);
CREATE TABLE IF NOT EXISTS release_requests (
    request_id TEXT PRIMARY KEY,
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    edition_id TEXT,
    FOREIGN KEY (wall_id, edition_id) REFERENCES editions(wall_id, edition_id)
);
CREATE TABLE IF NOT EXISTS delivery_permits (
    permit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    sample_id TEXT NOT NULL UNIQUE,
    side TEXT NOT NULL CHECK (side IN ('left', 'right')),
    needs_seam INTEGER NOT NULL CHECK (needs_seam IN (0, 1))
);
CREATE INDEX IF NOT EXISTS delivery_permits_wall ON delivery_permits(wall_id);
'''


def connect_edition_store(path):
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def initialize_edition_store(path):
    with closing(connect_edition_store(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')


@contextmanager
def edition_transaction(path):
    with closing(connect_edition_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db
