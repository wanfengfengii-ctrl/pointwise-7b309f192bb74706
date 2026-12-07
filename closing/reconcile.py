from dataclasses import dataclass

from art.geometry import SIDES, side_columns
from delivery.receipts import TakeReceipt
from wire import Problem


@dataclass(frozen=True)
class MatchedSides:
    left: TakeReceipt
    right: TakeReceipt


def _check_panel(receipt, sample_id, wall_id):
    panel = receipt.panel
    if (receipt.sample_id != sample_id or panel is None or panel.wall_id != wall_id
            or panel.side != receipt.side):
        raise Problem(409, 'INVALID_SIDE_COVERAGE', 'receipt does not describe a delivered side of this wall')
    geometry = panel.geometry
    expected_first, expected_last = side_columns(geometry, receipt.side)
    if ((panel.first_col, panel.last_col) != (expected_first, expected_last)
            or panel.grid.height != geometry.height
            or panel.grid.width != expected_last - expected_first + 1):
        raise Problem(409, 'INVALID_SIDE_COVERAGE', 'panel does not cover its required global coordinates')
    if panel.column_sources is not None:
        expected_columns = {
            str(column) for column in range(expected_first, expected_last + 1)
        }
        if set(panel.column_sources) != expected_columns or any(
                not isinstance(source, str) or not source
                for source in panel.column_sources.values()):
            raise Problem(409, 'INVALID_SIDE_SOURCES', 'panel has invalid column sources')
        return
    expected_sources = set(('seam', receipt.side)).intersection(geometry.regions)
    if (set(panel.sources) != expected_sources
            or any(not isinstance(source, str) or not source for source in panel.sources.values())):
        raise Problem(409, 'INVALID_SIDE_SOURCES', 'panel has invalid region sources')


def _seam_rows(panel):
    start = panel.geometry.seam_start - panel.first_col
    stop = panel.geometry.seam_end - panel.first_col + 1
    return tuple(row[start:stop] for row in panel.grid.rows)


def _seam_source(panel):
    if panel.column_sources is not None:
        return tuple(
            panel.column_sources[str(column)]
            for column in range(panel.geometry.seam_start, panel.geometry.seam_end + 1)
        )
    return (panel.sources['seam'],)


def reconcile_sides(sample_id, wall_id, receipts):
    if len(receipts) < 2:
        raise Problem(409, 'INCOMPLETE_SAMPLE', 'both delivered sides are required')
    by_side = {receipt.side: receipt for receipt in receipts}
    if len(receipts) != 2 or set(by_side) != set(SIDES):
        raise Problem(409, 'INVALID_SIDE_COVERAGE', 'expected one delivered receipt for each side')
    left, right = by_side['left'], by_side['right']
    for receipt in (left, right):
        _check_panel(receipt, sample_id, wall_id)
    if left.panel.geometry != right.panel.geometry:
        raise Problem(409, 'INVALID_SIDE_COVERAGE', 'panels disagree on wall geometry')
    if (_seam_rows(left.panel) != _seam_rows(right.panel)
            or _seam_source(left.panel) != _seam_source(right.panel)):
        raise Problem(409, 'SAMPLE_SEAM_MISMATCH', 'the delivered seams disagree in values or source')
    return MatchedSides(left, right)
