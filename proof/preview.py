from dataclasses import dataclass

from art.geometry import REGIONS, classify_cell
from proof.diff import CellChange, diff_cells


@dataclass(frozen=True)
class ProofPreview:
    changes: tuple[tuple[CellChange, str], ...]

    @property
    def affected_regions(self):
        present = {region for _, region in self.changes}
        return tuple(region for region in REGIONS if region in present)

    def to_payload(self):
        return {
            'changes': [
                {'row': change.row, 'col': change.col, 'old': change.old,
                 'new': change.new, 'region': region}
                for change, region in self.changes
            ],
            'affected_regions': list(self.affected_regions),
        }

    @classmethod
    def from_payload(cls, data):
        return cls(tuple(
            (CellChange(item['row'], item['col'], item['old'], item['new']), item['region'])
            for item in data['changes']
        ))


def preview_correction(base_grid, geometry, edits):
    return ProofPreview(tuple(
        (change, classify_cell(geometry, change.row, change.col))
        for change in diff_cells(base_grid, edits)
    ))
