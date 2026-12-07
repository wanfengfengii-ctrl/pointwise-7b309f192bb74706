from dataclasses import dataclass
from http.client import HTTPException

from art.catalog import get_wall
from art.geometry import SIDES, WallGeometry
from edition.history import EditionRecord, get_current_edition
from edition.store import edition_transaction
from wire import Problem, request_json, resource


@dataclass(frozen=True)
class EditionBasis:
    record: EditionRecord
    geometry: WallGeometry

    def to_payload(self):
        return {**self.record.to_payload(), 'geometry': self.geometry.to_payload()}


@dataclass(frozen=True)
class DeliveryPermit:
    permit_id: int
    basis: EditionBasis

    def to_payload(self):
        return {'permit_id': self.permit_id, 'basis': self.basis.to_payload()}


def read_delivery_basis(db, wall_id):
    wall = get_wall(db, wall_id)
    record = get_current_edition(db, wall_id)
    if record is None:
        raise Problem(404, 'NO_EDITION', 'wall has no formal edition')
    return EditionBasis(record, wall.geometry)


def blocking_permits(db, wall_id, affected_regions):
    affected = set(affected_regions)
    if not affected:
        return ()
    rows = db.execute(
        'SELECT permit_id, side, needs_seam FROM delivery_permits '
        'WHERE wall_id = ? ORDER BY permit_id', (wall_id,),
    )
    return tuple(row['permit_id'] for row in rows
                 if row['side'] in affected or (row['needs_seam'] and 'seam' in affected))


def fence_from_delivery(delivery_url, permit_id):
    if delivery_url is None:
        return None
    try:
        status, result = request_json(delivery_url, resource('/handoff/fences', permit_id), {}, timeout=2)
    except (OSError, HTTPException, ValueError):
        return None
    if (status == 200 and result.get('permit_id') == permit_id
            and result.get('outcome') in ('used', 'revoked')):
        return result['outcome']
    return None


def settle_permit(path, permit_id, fence):
    outcome = fence(permit_id)
    if outcome not in ('used', 'revoked'):
        return False
    # A terminal outcome in the delivery store survives removal of the active permit here.
    with edition_transaction(path) as db:
        db.execute('DELETE FROM delivery_permits WHERE permit_id = ?', (permit_id,))
    return True


def reserve_delivery_basis(path, wall_id, sample_id, side, needs_seam, fence):
    if side not in SIDES or type(needs_seam) is not bool:
        raise Problem(400, 'INVALID_PERMIT', 'permit requires a side and a seam requirement')
    for attempt in range(2):
        with edition_transaction(path) as db:
            basis = read_delivery_basis(db, wall_id)
            active = db.execute(
                'SELECT permit_id, wall_id FROM delivery_permits WHERE sample_id = ?', (sample_id,)
            ).fetchone()
            if active is None:
                created = db.execute(
                    'INSERT INTO delivery_permits(wall_id, sample_id, side, needs_seam) VALUES (?, ?, ?, ?)',
                    (wall_id, sample_id, side, int(needs_seam)),
                )
                return DeliveryPermit(created.lastrowid, basis)
            if active['wall_id'] != wall_id:
                raise Problem(409, 'SAMPLE_ID_CONFLICT', 'sample uses another wall')
        if attempt == 0 and settle_permit(path, active['permit_id'], fence):
            continue
        break
    raise Problem(202, 'PENDING', 'the prior permit outcome is unresolved', sample_id=sample_id)
