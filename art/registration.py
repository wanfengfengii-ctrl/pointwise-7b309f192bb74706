from art.catalog import Wall, get_wall, insert_wall
from art.geometry import make_geometry
from art.grid import parse_grid
from edition.store import edition_transaction
from wire import Problem, identifier


def register_wall(path, wall_id, rows, seam):
    wall_id = identifier(wall_id, 'wall_id')
    grid = parse_grid(rows)
    geometry = make_geometry(grid.width, grid.height, seam)
    candidate = Wall(wall_id, grid, geometry)
    with edition_transaction(path) as db:
        original = get_wall(db, wall_id, required=False)
        if original is not None:
            if original != candidate:
                raise Problem(409, 'WALL_ID_CONFLICT', 'wall_id is bound to a different base grid')
            return original
        insert_wall(db, candidate)
    return candidate
