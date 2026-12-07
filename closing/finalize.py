from closing.archive import ClosingReport, read_report, save_report
from closing.assembly import assemble_grid
from closing.reconcile import reconcile_sides
from delivery.orders import get_sample
from delivery.receipts import list_delivered_sides
from delivery.store import delivery_transaction
from wire import identifier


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
        report = ClosingReport(sample_id, order.wall_id, grid, sources, matched.left, matched.right)
        save_report(db, report)
        return report
