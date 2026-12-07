import json
from dataclasses import dataclass

from art.geometry import WallGeometry
from art.grid import Grid, parse_grid
from delivery.receipts import TakeReceipt
from wire import Problem, json_text


@dataclass(frozen=True)
class ClosingReport:
    sample_id: str
    wall_id: str
    grid: Grid
    sources: dict[str, str]
    left: TakeReceipt
    right: TakeReceipt
    geometry: WallGeometry | None = None
    column_sources: dict[str, str] | None = None

    def to_payload(self):
        payload = {
            'sample_id': self.sample_id, 'wall_id': self.wall_id, 'status': 'closed',
            'rows': list(self.grid.rows), 'sources': dict(self.sources),
            'takes': {'left': self.left.to_payload(), 'right': self.right.to_payload()},
        }
        if self.geometry is not None:
            payload['geometry'] = self.geometry.to_payload()
        if self.column_sources is not None:
            payload['column_sources'] = dict(self.column_sources)
        return payload

    @classmethod
    def from_payload(cls, data):
        geometry = WallGeometry.from_payload(data['geometry']) if 'geometry' in data else None
        return cls(data['sample_id'], data['wall_id'], parse_grid(data['rows']), dict(data['sources']),
                   TakeReceipt.from_payload(data['takes']['left']),
                   TakeReceipt.from_payload(data['takes']['right']),
                   geometry, data.get('column_sources'))


def read_report(db, sample_id, *, required=True):
    row = db.execute('SELECT report FROM closings WHERE sample_id = ?', (sample_id,)).fetchone()
    if row is None:
        if required:
            raise Problem(404, 'CLOSING_NOT_FOUND', 'sample has no fixed closing report')
        return None
    return ClosingReport.from_payload(json.loads(row['report']))


def save_report(db, report):
    db.execute('INSERT INTO closings(sample_id, report) VALUES (?, ?)',
               (report.sample_id, json_text(report.to_payload())))
