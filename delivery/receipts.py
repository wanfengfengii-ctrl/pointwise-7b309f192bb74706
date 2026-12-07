import json
from dataclasses import dataclass

from delivery.render import DeliveredSide
from delivery.store import delivery_transaction
from wire import Problem, json_text


@dataclass(frozen=True)
class TakeReceipt:
    request_id: str
    sample_id: str
    side: str
    panel: DeliveredSide | None = None

    def to_payload(self):
        identity = {'request_id': self.request_id, 'sample_id': self.sample_id, 'side': self.side}
        if self.panel is None:
            return {**identity, 'status': 'pending', 'error': 'PENDING'}
        return {**identity, 'status': 'delivered', 'receipt_id': f'take:{self.request_id}',
                'panel': self.panel.to_payload()}

    @classmethod
    def from_payload(cls, data):
        panel = DeliveredSide.from_payload(data['panel']) if 'panel' in data else None
        return cls(data['request_id'], data['sample_id'], data['side'], panel)


def _receipt(row):
    panel = None if row['panel'] is None else DeliveredSide.from_payload(json.loads(row['panel']))
    return TakeReceipt(row['request_id'], row['sample_id'], row['side'], panel)


def find_take_request(db, request_id):
    row = db.execute('SELECT * FROM take_requests WHERE request_id = ?', (request_id,)).fetchone()
    return None if row is None else _receipt(row)


def find_side_request(db, sample_id, side):
    row = db.execute('SELECT * FROM take_requests WHERE sample_id = ? AND side = ?',
                     (sample_id, side)).fetchone()
    return None if row is None else _receipt(row)


def list_delivered_sides(db, sample_id):
    rows = db.execute('SELECT * FROM take_requests WHERE sample_id = ? AND panel IS NOT NULL ORDER BY side',
                      (sample_id,))
    return tuple(_receipt(row) for row in rows)


def bind_take_request(db, request_id, sample_id, side):
    db.execute('INSERT INTO take_requests(request_id, sample_id, side) VALUES (?, ?, ?)',
               (request_id, sample_id, side))
    return TakeReceipt(request_id, sample_id, side)


def save_take_receipt(db, receipt):
    if receipt.panel is None:
        raise ValueError('a formal receipt requires a panel')
    changed = db.execute(
        'UPDATE take_requests SET panel = ? WHERE request_id = ? AND sample_id = ? '
        'AND side = ? AND panel IS NULL',
        (json_text(receipt.panel.to_payload()), receipt.request_id, receipt.sample_id, receipt.side),
    )
    if changed.rowcount != 1:
        raise Problem(409, 'TAKE_ID_CONFLICT', 'receipt requires its matching pending request')


def permit_outcome(db, permit_id):
    row = db.execute('SELECT outcome FROM permit_outcomes WHERE permit_id = ?', (permit_id,)).fetchone()
    return None if row is None else row['outcome']


def record_permit_use(db, permit_id, request_id):
    db.execute('INSERT INTO permit_outcomes(permit_id, outcome, request_id) VALUES (?, ?, ?)',
               (permit_id, 'used', request_id))


def fence_take_permit(path, permit_id):
    with delivery_transaction(path) as db:
        db.execute(
            "INSERT INTO permit_outcomes(permit_id, outcome) VALUES (?, 'revoked') "
            'ON CONFLICT(permit_id) DO NOTHING', (permit_id,),
        )
        return permit_outcome(db, permit_id)
