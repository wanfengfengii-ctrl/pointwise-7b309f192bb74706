from art.catalog import get_wall
from art.grid import replace_cells
from edition.handoff import blocking_permits, settle_permit
from edition.history import (EditionRecord, bind_release_request, find_release_request,
                             get_current_edition, get_edition, save_release)
from edition.regions import derive_correction_column_sources, derive_region_sources
from edition.store import edition_transaction
from proof.drafts import get_draft
from wire import Problem, identifier, positive_int


def release_edition(path, wall_id, proof_id, request_id, fence):
    wall_id = identifier(wall_id, 'wall_id')
    proof_id = positive_int(proof_id, 'proof_id')
    request_id = identifier(request_id, 'request_id')
    for attempt in range(2):
        with edition_transaction(path) as db:
            original = find_release_request(db, request_id)
            if original is not None:
                if (original.wall_id, original.proof_id) != (wall_id, proof_id):
                    raise Problem(409, 'RELEASE_ID_CONFLICT', 'release request is bound to another proof')
                if original.edition_id is not None:
                    return get_edition(db, wall_id, original.edition_id)

            wall = get_wall(db, wall_id)
            draft = get_draft(db, proof_id)
            if draft.wall_id != wall_id:
                raise Problem(409, 'PROOF_WALL_CONFLICT', 'proof belongs to another wall')
            current = get_current_edition(db, wall_id)
            base_id = current.edition_id if current else wall.base_id
            if draft.base_id != base_id:
                raise Problem(409, 'STALE_PROOF', 'proof is not based on the current formal grid')

            if original is None:
                bind_release_request(db, request_id, wall_id, proof_id)
            affected_regions = draft.preview.affected_regions
            affected_columns = tuple(sorted({change.col for change, _ in draft.preview.changes}))
            blockers = blocking_permits(db, wall_id, affected_columns)
            if not blockers:
                number = current.number + 1 if current else 0
                edition_id = f'{wall_id}:E{number}'
                base_grid = current.grid if current else wall.grid
                replacements = {(change.row, change.col): change.new
                                for change, _ in draft.preview.changes}
                grid = replace_cells(base_grid, replacements)
                geometry = current.geometry if current is not None else wall.geometry
                if current is not None and current.column_sources is not None:
                    sources = dict(current.sources)
                    column_sources = derive_correction_column_sources(
                        current.column_sources, affected_columns, edition_id)
                else:
                    sources = derive_region_sources(wall.geometry, current.sources if current else None,
                                                    affected_regions, edition_id)
                    column_sources = None
                result = EditionRecord(wall_id, edition_id, number, base_id, grid, sources,
                                       geometry, column_sources)
                save_release(db, result, request_id)
                return result
        if attempt == 0:
            # A permit can be granted while the remote outcomes are being checked.
            # The next transaction rechecks the current base and remaining permits together.
            for permit_id in blockers:
                if not settle_permit(path, permit_id, fence):
                    break
    raise Problem(202, 'PENDING', 'an affected delivery outcome is unresolved', request_id=request_id)
