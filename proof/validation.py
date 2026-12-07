from dataclasses import dataclass

from art.geometry import classify_cell
from wire import Problem


@dataclass(frozen=True)
class CellEdit:
    row: int
    col: int
    value: str

    def to_payload(self):
        return {'row': self.row, 'col': self.col, 'value': self.value}


def validate_edits(geometry, raw_edits):
    if not isinstance(raw_edits, list):
        raise Problem(400, 'INVALID_EDITS', 'edits must be a list')
    cells = {}
    for raw in raw_edits:
        if not isinstance(raw, dict):
            raise Problem(400, 'INVALID_EDIT', 'an edit must be an object')
        row, col, value = raw.get('row'), raw.get('col'), raw.get('value')
        classify_cell(geometry, row, col)
        if not isinstance(value, str) or len(value) != 1:
            raise Problem(400, 'INVALID_CELL', 'an edit value must be one character')
        key = (row, col)
        if key in cells and cells[key] != value:
            raise Problem(400, 'CONFLICTING_EDITS', f'different values at row {row}, column {col}')
        cells[key] = value
    return tuple(CellEdit(row, col, value) for (row, col), value in sorted(cells.items()))
