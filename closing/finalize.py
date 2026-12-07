from closing.archive import ClosingReport, read_report, save_report
from closing.assembly import assemble_grid
from closing.reconcile import reconcile_sides
from delivery.orders import get_sample
from delivery.receipts import list_delivered_sides
from delivery.store import delivery_transaction
from wire import identifier


def _merged_column_sources(matched):
    left, right = matched.left.panel, matched.right.panel
    if left.column_sources is None and right.column_sources is None:
        return None
    merged = {}
    # Old-style receipts only carry region sources; expand them into per-column sources.
    for panel in (left, right):
        if panel.column_sources is not None:
            merged.update(panel.column_sources)
        else:
            geometry = panel.geometry
            for column in range(panel.first_col, panel.last_col + 1):
                if column < geometry.seam_start:
                    region = 'left'
                elif column > geometry.seam_end:
                    region = 'right'
                else:
                    region = 'seam'
                merged.setdefault(str(column), panel.sources[region])
    return merged


def close_sample(path, sample_id):
    sample_id = identifier(sample_id, 'sample_id')
    with delivery_transaction(path) as db:
        original = read_report(db, sample_id, required=False)
        if original is not None:
            return original
        order = get_sample(db, sample_id)
        delivered = list_delivered_sides(db, sample_id)
        matched = reconcile_sides(sample_id, order.wall_id, delivered)
        grid = assemble_grid(matched)
        sources = {**matched.left.panel.sources, **matched.right.panel.sources}
        column_sources = _merged_column_sources(matched)
        geometry = matched.left.panel.geometry if column_sources is not None else None
        report = ClosingReport(sample_id, order.wall_id, grid, sources,
                               matched.left, matched.right, geometry, column_sources)
        save_report(db, report)
        return report
