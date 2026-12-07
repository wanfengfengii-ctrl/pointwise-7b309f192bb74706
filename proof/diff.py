from dataclasses import dataclass

from art.grid import read_cell


@dataclass(frozen=True)
class CellChange:
    row: int
    col: int
    old: str
    new: str


def diff_cells(base_grid, edits):
    changes = []
    for edit in sorted(edits, key=lambda item: (item.row, item.col)):
        old = read_cell(base_grid, edit.row, edit.col)
        if old != edit.value:
            changes.append(CellChange(edit.row, edit.col, old, edit.value))
    return tuple(changes)
