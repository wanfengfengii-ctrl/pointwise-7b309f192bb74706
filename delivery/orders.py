from dataclasses import dataclass

from art.geometry import SIDES
from delivery.edition_client import get_published_snapshot
from delivery.receipts import list_delivered_sides
from delivery.store import delivery_transaction
from wire import Problem, identifier


@dataclass(frozen=True)
class SampleOrder:
    sample_id: str
    wall_id: str
    available: tuple[str, ...]

    def to_payload(self):
        status = {0: 'complete', 1: 'partial', 2: 'open'}[len(self.available)]
        return {'sample_id': self.sample_id, 'wall_id': self.wall_id,
                'status': status, 'available': list(self.available)}


def get_sample(db, sample_id, *, required=True):
    row = db.execute('SELECT wall_id FROM samples WHERE sample_id = ?', (sample_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'SAMPLE_NOT_FOUND', 'sample is not open')
        return None
    delivered = {receipt.side for receipt in list_delivered_sides(db, sample_id)}
    return SampleOrder(sample_id, row['wall_id'], tuple(side for side in SIDES if side not in delivered))


def _matching_order(order, wall_id):
    if order.wall_id != wall_id:
        raise Problem(409, 'SAMPLE_ID_CONFLICT', 'sample_id is bound to a different wall')
    return order


def open_sample(path, edition_url, wall_id, sample_id):
    wall_id = identifier(wall_id, 'wall_id')
    sample_id = identifier(sample_id, 'sample_id')
    with delivery_transaction(path) as db:
        original = get_sample(db, sample_id, required=False)
        if original is not None:
            return _matching_order(original, wall_id)
    get_published_snapshot(edition_url, wall_id)
    with delivery_transaction(path) as db:
        original = get_sample(db, sample_id, required=False)
        if original is not None:
            return _matching_order(original, wall_id)
        db.execute('INSERT INTO samples(sample_id, wall_id) VALUES (?, ?)', (sample_id, wall_id))
        return SampleOrder(sample_id, wall_id, SIDES)
