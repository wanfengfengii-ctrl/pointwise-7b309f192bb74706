from art.catalog import get_wall
from art.geometry import make_geometry
from edition.handoff import layout_blocking_permits, settle_permit
from edition.history import (EditionRecord, bind_layout_request, find_layout_request,
                             get_current_edition, get_edition, save_layout_release)
from edition.regions import derive_layout_column_sources
from edition.store import edition_transaction
from wire import Problem, identifier, positive_int


def _validate_target(db, wall, current, base_id, column):
    if current is None:
        raise Problem(404, 'NO_EDITION', 'wall has no formal edition')
    base_record = get_edition(db, wall.wall_id, base_id)
    if base_record.edition_id != current.edition_id:
        raise Problem(409, 'STALE_LAYOUT_BASE', 'base_id is not the current formal edition')
    if current.column_sources is not None:
        raise Problem(409, 'LAYOUT_ALREADY_RELEASED', 'the wall seam has already been relocated')
    geometry = wall.geometry
    if geometry.seam_start != geometry.seam_end:
        raise Problem(409, 'LAYOUT_NOT_SUPPORTED', 'seam relocation requires a one-column seam')
    old_column = geometry.seam_start
    if abs(column - old_column) != 1:
        raise Problem(409, 'INVALID_LAYOUT_COLUMN',
                      'the new seam must be the adjacent interior column')
    if not 1 < column < geometry.width or not 1 < old_column < geometry.width:
        raise Problem(409, 'INVALID_LAYOUT_COLUMN', 'both seam columns must be interior columns')


def release_layout(path, wall_id, base_id, column, request_id, fence):
    wall_id = identifier(wall_id, 'wall_id')
    base_id = identifier(base_id, 'base_id')
    column = positive_int(column, 'column')
    request_id = identifier(request_id, 'request_id')
    for attempt in range(2):
        with edition_transaction(path) as db:
            original = find_layout_request(db, request_id)
            if original is not None:
                if (original.wall_id, original.base_id, original.column) != (wall_id, base_id, column):
                    raise Problem(409, 'LAYOUT_ID_CONFLICT',
                                  'layout request is bound to another wall, base or column')
                if original.edition_id is not None:
                    return get_edition(db, wall_id, original.edition_id)

            wall = get_wall(db, wall_id)
            current = get_current_edition(db, wall_id)
            _validate_target(db, wall, current, base_id, column)
            if original is None:
                bind_layout_request(db, request_id, wall_id, base_id, column)

            blockers = layout_blocking_permits(db, wall_id)
            if not blockers:
                geometry = make_geometry(wall.geometry.width, wall.geometry.height, (column, column))
                number = current.number + 1
                edition_id = f'{wall_id}:E{number}'
                column_sources = derive_layout_column_sources(wall.geometry, current.sources)
                result = EditionRecord(wall_id, edition_id, number, current.edition_id,
                                       current.grid, dict(current.sources), geometry, column_sources)
                save_layout_release(db, result, request_id)
                return result
        if attempt == 0:
            for permit_id in blockers:
                if not settle_permit(path, permit_id, fence):
                    break
    raise Problem(202, 'PENDING', 'an affected delivery outcome is unresolved', request_id=request_id)
