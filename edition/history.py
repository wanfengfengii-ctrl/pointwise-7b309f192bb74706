import json
from dataclasses import dataclass

from art.catalog import Wall
from art.grid import Grid, parse_grid
from edition.regions import RegionSources
from wire import Problem, json_text


@dataclass(frozen=True)
class EditionRecord:
    wall_id: str
    edition_id: str
    number: int
    base_id: str
    grid: Grid
    sources: RegionSources

    def to_payload(self):
        return {'wall_id': self.wall_id, 'edition_id': self.edition_id,
                'number': self.number, 'base_id': self.base_id,
                'rows': list(self.grid.rows), 'sources': dict(self.sources)}


@dataclass(frozen=True)
class ReleaseRequest:
    wall_id: str
    proof_id: int
    edition_id: str | None


def _record(row):
    return EditionRecord(row['wall_id'], row['edition_id'], row['number'], row['base_id'],
                         parse_grid(json.loads(row['grid'])), json.loads(row['sources']))


def get_edition(db, wall_id, edition_id):
    row = db.execute(
        'SELECT * FROM editions WHERE wall_id = ? AND edition_id = ?', (wall_id, edition_id)
    ).fetchone()
    if row is None:
        raise Problem(404, 'EDITION_NOT_FOUND', 'formal edition is not recorded for this wall')
    return _record(row)


def get_current_edition(db, wall_id):
    row = db.execute(
        'SELECT * FROM editions WHERE wall_id = ? ORDER BY number DESC LIMIT 1', (wall_id,)
    ).fetchone()
    return None if row is None else _record(row)


def resolve_proof_base(db, wall: Wall, base_id):
    if base_id == wall.base_id:
        return wall.grid
    return get_edition(db, wall.wall_id, base_id).grid


def find_release_request(db, request_id):
    row = db.execute(
        'SELECT wall_id, proof_id, edition_id FROM release_requests WHERE request_id = ?',
        (request_id,),
    ).fetchone()
    return None if row is None else ReleaseRequest(row['wall_id'], row['proof_id'], row['edition_id'])


def bind_release_request(db, request_id, wall_id, proof_id):
    db.execute(
        'INSERT INTO release_requests(request_id, wall_id, proof_id) VALUES (?, ?, ?)',
        (request_id, wall_id, proof_id),
    )


def save_release(db, record, request_id):
    db.execute(
        'INSERT INTO editions(wall_id, edition_id, number, base_id, grid, sources) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        (record.wall_id, record.edition_id, record.number, record.base_id,
         json_text(record.grid.rows), json_text(record.sources)),
    )
    db.execute('UPDATE release_requests SET edition_id = ? WHERE request_id = ?',
               (record.edition_id, request_id))
