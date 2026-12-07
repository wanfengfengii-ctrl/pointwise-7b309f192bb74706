import json
from dataclasses import dataclass

from art.catalog import Wall
from art.geometry import WallGeometry, make_geometry
from art.grid import Grid, parse_grid
from edition.regions import RegionSources
from wire import Problem, json_text


ColumnSources = dict[str, str]


@dataclass(frozen=True)
class EditionRecord:
    wall_id: str
    edition_id: str
    number: int
    base_id: str
    grid: Grid
    sources: RegionSources
    geometry: WallGeometry
    column_sources: ColumnSources | None = None

    def to_payload(self):
        payload = {'wall_id': self.wall_id, 'edition_id': self.edition_id,
                   'number': self.number, 'base_id': self.base_id,
                   'rows': list(self.grid.rows), 'sources': dict(self.sources),
                   'geometry': self.geometry.to_payload()}
        if self.column_sources is not None:
            payload['column_sources'] = dict(self.column_sources)
        return payload


@dataclass(frozen=True)
class ReleaseRequest:
    wall_id: str
    proof_id: int
    edition_id: str | None


@dataclass(frozen=True)
class LayoutRequest:
    wall_id: str
    base_id: str
    column: int
    edition_id: str | None


def _record(row):
    grid = parse_grid(json.loads(row['grid']))
    geometry = make_geometry(grid.width, grid.height, (row['seam_start'], row['seam_end']))
    column_sources = (json.loads(row['column_sources'])
                      if row['column_sources'] is not None else None)
    return EditionRecord(row['wall_id'], row['edition_id'], row['number'], row['base_id'],
                         grid, json.loads(row['sources']), geometry, column_sources)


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
        'INSERT INTO editions(wall_id, edition_id, number, base_id, grid, sources, '
        'seam_start, seam_end, column_sources) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (record.wall_id, record.edition_id, record.number, record.base_id,
         json_text(record.grid.rows), json_text(record.sources),
         record.geometry.seam_start, record.geometry.seam_end,
         None if record.column_sources is None else json_text(record.column_sources)),
    )
    db.execute('UPDATE release_requests SET edition_id = ? WHERE request_id = ?',
               (record.edition_id, request_id))


def find_layout_request(db, request_id):
    row = db.execute(
        'SELECT wall_id, base_id, column, edition_id FROM layout_requests WHERE request_id = ?',
        (request_id,),
    ).fetchone()
    return None if row is None else LayoutRequest(row['wall_id'], row['base_id'],
                                                  row['column'], row['edition_id'])


def bind_layout_request(db, request_id, wall_id, base_id, column):
    db.execute(
        'INSERT INTO layout_requests(request_id, wall_id, base_id, column) VALUES (?, ?, ?, ?)',
        (request_id, wall_id, base_id, column),
    )


def save_layout_release(db, record, request_id):
    db.execute(
        'INSERT INTO editions(wall_id, edition_id, number, base_id, grid, sources, '
        'seam_start, seam_end, column_sources) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (record.wall_id, record.edition_id, record.number, record.base_id,
         json_text(record.grid.rows), json_text(record.sources),
         record.geometry.seam_start, record.geometry.seam_end,
         json_text(record.column_sources)),
    )
    db.execute('UPDATE layout_requests SET edition_id = ? WHERE request_id = ?',
               (record.edition_id, request_id))
