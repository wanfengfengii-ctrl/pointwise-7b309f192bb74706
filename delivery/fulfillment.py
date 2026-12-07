from art.geometry import SIDES
from delivery.edition_client import acquire_published_basis
from delivery.orders import get_sample
from delivery.receipts import (TakeReceipt, bind_take_request, find_side_request, find_take_request,
                               list_delivered_sides, permit_outcome, record_permit_use, save_take_receipt)
from delivery.render import preserve_delivered_seam, preserve_delivered_seam_columns, render_side
from delivery.store import delivery_transaction
from wire import Problem, identifier


def _check_binding(receipt, sample_id, side):
    if (receipt.sample_id, receipt.side) != (sample_id, side):
        raise Problem(409, 'TAKE_ID_CONFLICT', 'request_id is bound to a different sample or side')


def _prepare_take(path, sample_id, side, request_id):
    with delivery_transaction(path) as db:
        original = find_take_request(db, request_id)
        if original is not None:
            _check_binding(original, sample_id, side)
        order = get_sample(db, sample_id)
        if original is None:
            if find_side_request(db, sample_id, side) is not None:
                raise Problem(409, 'SIDE_REQUEST_EXISTS', 'this side has an original request_id')
            original = bind_take_request(db, request_id, sample_id, side)
        return order, original


def _frozen_columns(first_panel):
    return list(range(first_panel.geometry.seam_start, first_panel.geometry.seam_end + 1))


def _complete_take(path, request, grant):
    with delivery_transaction(path) as db:
        original = find_take_request(db, request.request_id)
        if original.panel is not None:
            return original
        if permit_outcome(db, grant.permit_id) == 'revoked':
            return None

        snapshot = grant.snapshot
        grid, sources = snapshot.grid, snapshot.sources
        column_sources = snapshot.column_sources
        prior = list_delivered_sides(db, request.sample_id)
        geometry = snapshot.geometry
        if prior:
            first_panel = prior[0].panel
            if column_sources is not None:
                grid, column_sources = preserve_delivered_seam_columns(
                    grid, column_sources, first_panel)
            else:
                grid, sources = preserve_delivered_seam(grid, sources, first_panel)
            geometry = first_panel.geometry
        panel = render_side(snapshot.wall_id, request.side, geometry, grid, sources, column_sources)
        result = TakeReceipt(request.request_id, request.sample_id, request.side, panel)
        save_take_receipt(db, result)
        record_permit_use(db, grant.permit_id, result.request_id)
        return result


def take_side(path, edition_url, sample_id, side, request_id, *, before_take=None):
    sample_id = identifier(sample_id, 'sample_id')
    request_id = identifier(request_id, 'request_id')
    if side not in SIDES:
        raise Problem(400, 'INVALID_SIDE', 'side must be left or right')
    for _ in range(2):
        order, request = _prepare_take(path, sample_id, side, request_id)
        if request.panel is not None:
            return request
        frozen_columns = ()
        with delivery_transaction(path) as db:
            prior = list_delivered_sides(db, sample_id)
            if prior:
                frozen_columns = _frozen_columns(prior[0].panel)
        try:
            grant = acquire_published_basis(edition_url, order.wall_id, sample_id, side,
                                            needs_seam=len(order.available) == len(SIDES),
                                            frozen_columns=frozen_columns)
        except Problem as error:
            if error.status == 202:
                # A concurrent rethrow of the same request may already have fixed its receipt.
                with delivery_transaction(path) as db:
                    return find_take_request(db, request_id)
            raise
        if before_take is not None:
            before_take(request, grant)
        result = _complete_take(path, request, grant)
        if result is not None:
            return result
    with delivery_transaction(path) as db:
        return find_take_request(db, request_id)
