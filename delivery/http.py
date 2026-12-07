from contextlib import closing

from closing.archive import read_report
from closing.finalize import close_sample
from delivery.fulfillment import take_side
from delivery.orders import open_sample
from delivery.receipts import fence_take_permit, find_take_request
from delivery.store import connect_delivery_store, initialize_delivery_store
from wire import JsonHandler, Problem, loopback_server


class DeliveryHandler(JsonHandler):
    def route(self, method, parts, body):
        path = self.server.store_path
        if method == 'POST':
            match parts:
                case ('samples',):
                    order = open_sample(path, self.server.edition_url, body.get('wall_id'),
                                        body.get('sample_id'))
                    return 200, order.to_payload()
                case ('takes',):
                    receipt = take_side(path, self.server.edition_url, body.get('sample_id'),
                                        body.get('side'), body.get('request_id'),
                                        before_take=self.server.before_take)
                    if receipt.panel is not None and self.server.drop_reply is not None:
                        if self.server.drop_reply(receipt):
                            return None
                    return (200 if receipt.panel is not None else 202), receipt.to_payload()
                case ('closings',):
                    return 200, close_sample(path, body.get('sample_id')).to_payload()
                case ('handoff', 'fences', key):
                    if (not key.isascii() or not key.isdecimal() or len(key) > 19
                            or not 0 < int(key) <= 2**63 - 1):
                        raise Problem(400, 'INVALID_PERMIT', 'invalid permit identifier')
                    permit_id = int(key)
                    if self.server.fence_available is not None and not self.server.fence_available(permit_id):
                        return None
                    return 200, {'permit_id': permit_id, 'outcome': fence_take_permit(path, permit_id)}
        else:
            match parts:
                case ('takes', request_id):
                    with closing(connect_delivery_store(path)) as db:
                        receipt = find_take_request(db, request_id)
                    if receipt is None:
                        raise Problem(404, 'TAKE_NOT_FOUND', 'take request is not registered')
                    return (200 if receipt.panel is not None else 202), receipt.to_payload()
                case ('closings', sample_id):
                    with closing(connect_delivery_store(path)) as db:
                        report = read_report(db, sample_id)
                    return 200, report.to_payload()
        raise Problem(404, 'ROUTE_NOT_FOUND', 'unknown delivery route')


def serve_delivery(path, edition_url, port=0, *, before_take=None, drop_reply=None, fence_available=None):
    initialize_delivery_store(path)
    server = loopback_server(DeliveryHandler, port)
    server.store_path = path
    server.edition_url = edition_url
    server.before_take = before_take
    server.drop_reply = drop_reply
    server.fence_available = fence_available
    return server
