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
    seam_start INTEGER,
    seam_end INTEGER,
    column_sources TEXT,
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
CREATE TABLE IF NOT EXISTS layout_requests (
    request_id TEXT PRIMARY KEY,
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    base_id TEXT NOT NULL,
    column INTEGER NOT NULL,
    edition_id TEXT,
    FOREIGN KEY (wall_id, edition_id) REFERENCES editions(wall_id, edition_id)
);
CREATE TABLE IF NOT EXISTS delivery_permits (
    permit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    wall_id TEXT NOT NULL REFERENCES walls(wall_id),
    sample_id TEXT NOT NULL UNIQUE,
    side TEXT NOT NULL CHECK (side IN ('left', 'right')),
    needs_seam INTEGER NOT NULL CHECK (needs_seam IN (0, 1)),
    first_col INTEGER,
    last_col INTEGER,
    frozen_columns TEXT
);
CREATE INDEX IF NOT EXISTS delivery_permits_wall ON delivery_permits(wall_id);
'''


def connect_edition_store(path):
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def _migrate(db):
    edition_columns = {row['name'] for row in db.execute('PRAGMA table_info(editions)')}
    if edition_columns and 'seam_start' not in edition_columns:
        db.executescript(
            'ALTER TABLE editions ADD COLUMN seam_start INTEGER;\n'
            'ALTER TABLE editions ADD COLUMN seam_end INTEGER;\n'
            'ALTER TABLE editions ADD COLUMN column_sources TEXT;\n'
            'UPDATE editions SET seam_start = ('
            'SELECT walls.seam_start FROM walls WHERE walls.wall_id = editions.wall_id),\n'
            'seam_end = (SELECT walls.seam_end FROM walls WHERE walls.wall_id = editions.wall_id);'
        )
    permit_columns = {row['name'] for row in db.execute('PRAGMA table_info(delivery_permits)')}
    if permit_columns and 'first_col' not in permit_columns:
        db.executescript(
            "ALTER TABLE delivery_permits ADD COLUMN first_col INTEGER;\n"
            "ALTER TABLE delivery_permits ADD COLUMN last_col INTEGER;\n"
            "ALTER TABLE delivery_permits ADD COLUMN frozen_columns TEXT;"
        )


def initialize_edition_store(path):
    with closing(connect_edition_store(path)) as db:
        db.executescript('BEGIN IMMEDIATE;\n' + SCHEMA + '\nCOMMIT;')
        _migrate(db)


@contextmanager
def edition_transaction(path):
    with closing(connect_edition_store(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db
