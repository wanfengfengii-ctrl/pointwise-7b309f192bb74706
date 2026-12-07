import json
from dataclasses import dataclass

from art.geometry import SIDES, WallGeometry, make_geometry, side_columns
from art.grid import Grid, parse_grid
from wire import Problem, json_text


@dataclass(frozen=True)
class Wall:
    wall_id: str
    grid: Grid
    geometry: WallGeometry

    @property
    def base_id(self):
        return f'base:{self.wall_id}'

    def to_payload(self):
        return {
            'wall_id': self.wall_id,
            'base_id': self.base_id,
            'rows': list(self.grid.rows),
            'geometry': self.geometry.to_payload(),
            'sides': {side: list(side_columns(self.geometry, side)) for side in SIDES},
        }


def get_wall(db, wall_id, *, required=True):
    row = db.execute(
        'SELECT grid, seam_start, seam_end FROM walls WHERE wall_id = ?', (wall_id,)
    ).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'WALL_NOT_FOUND', 'wall is not registered')
        return None
    grid = parse_grid(json.loads(row['grid']))
    geometry = make_geometry(grid.width, grid.height, (row['seam_start'], row['seam_end']))
    return Wall(wall_id, grid, geometry)


def insert_wall(db, wall):
    db.execute(
        'INSERT INTO walls(wall_id, grid, seam_start, seam_end) VALUES (?, ?, ?, ?)',
        (wall.wall_id, json_text(wall.grid.rows), wall.geometry.seam_start, wall.geometry.seam_end),
    )
