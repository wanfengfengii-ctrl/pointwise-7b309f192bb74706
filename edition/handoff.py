import json
from dataclasses import dataclass
from http.client import HTTPException

from art.catalog import get_wall
from art.geometry import SIDES, WallGeometry, side_columns
from edition.history import EditionRecord, get_current_edition
from edition.store import edition_transaction
from wire import Problem, json_text, request_json, resource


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
    return EditionBasis(record, record.geometry if record.geometry is not None else wall.geometry)


def _column_list(value, name):
    if not isinstance(value, (list, tuple)) or any(type(item) is not int for item in value):
        raise Problem(400, 'INVALID_PERMIT', f'{name} must be a list of integer columns')
    return tuple(value)


def blocking_permits(db, wall_id, affected_columns):
    affected = set(affected_columns)
    if not affected:
        return ()
    blockers = []
    for row in db.execute(
        'SELECT permit_id, first_col, last_col, frozen_columns FROM delivery_permits '
        'WHERE wall_id = ? ORDER BY permit_id', (wall_id,),
    ):
        first_col, last_col = row['first_col'], row['last_col']
        if first_col is None:
            # Permits reserved before column tracking existed block through the seam flag.
            continue
        frozen = set(json.loads(row['frozen_columns']) if row['frozen_columns'] is not None else ())
        covered = set(range(first_col, last_col + 1))
        if affected & (covered - frozen):
            blockers.append(row['permit_id'])
    return tuple(blockers)


def layout_blocking_permits(db, wall_id):
    rows = db.execute(
        'SELECT permit_id FROM delivery_permits WHERE wall_id = ? ORDER BY permit_id', (wall_id,),
    )
    return tuple(row['permit_id'] for row in rows)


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


def reserve_delivery_basis(path, wall_id, sample_id, side, needs_seam, fence,
                           frozen_columns=()):
    if side not in SIDES or type(needs_seam) is not bool:
        raise Problem(400, 'INVALID_PERMIT', 'permit requires a side and a seam requirement')
    frozen = _column_list(frozen_columns, 'frozen_columns')
    for attempt in range(2):
        with edition_transaction(path) as db:
            basis = read_delivery_basis(db, wall_id)
            first_col, last_col = side_columns(basis.geometry, side)
            active = db.execute(
                'SELECT permit_id, wall_id FROM delivery_permits WHERE sample_id = ?', (sample_id,)
            ).fetchone()
            if active is None:
                created = db.execute(
                    'INSERT INTO delivery_permits(wall_id, sample_id, side, needs_seam, '
                    'first_col, last_col, frozen_columns) VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (wall_id, sample_id, side, int(needs_seam), first_col, last_col,
                     json_text(list(frozen))),
                )
                return DeliveryPermit(created.lastrowid, basis)
            if active['wall_id'] != wall_id:
                raise Problem(409, 'SAMPLE_ID_CONFLICT', 'sample uses another wall')
        if attempt == 0 and settle_permit(path, active['permit_id'], fence):
            continue
        break
    raise Problem(202, 'PENDING', 'the prior permit outcome is unresolved', sample_id=sample_id)
