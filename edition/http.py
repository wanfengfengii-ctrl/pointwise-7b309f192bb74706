from contextlib import closing

from art.catalog import get_wall
from art.registration import register_wall
from edition.handoff import fence_from_delivery, read_delivery_basis, reserve_delivery_basis
from edition.history import get_edition
from edition.layout import release_layout
from edition.release import release_edition
from edition.store import connect_edition_store, initialize_edition_store
from proof.drafts import get_draft, submit_draft
from wire import JsonHandler, Problem, identifier, loopback_server


class EditionHandler(JsonHandler):
    def _fence(self, permit_id):
        return fence_from_delivery(self.server.delivery_url, permit_id)

    def route(self, method, parts, body):
        path = self.server.store_path
        if method == 'POST':
            if parts == ('walls',):
                wall = register_wall(path, body.get('wall_id'), body.get('rows'), body.get('seam'))
                return 200, wall.to_payload()
            if parts == ('proofs',):
                proof = submit_draft(path, body.get('wall_id'), body.get('base_id'), body.get('edits'))
                return 200, proof.to_payload()
            if parts == ('editions',):
                edition = release_edition(path, body.get('wall_id'), body.get('proof_id'),
                                          body.get('request_id'), self._fence)
                return 200, edition.to_payload()
            if parts == ('layout-releases',):
                edition = release_layout(path, body.get('wall_id'), body.get('base_id'),
                                         body.get('column'), body.get('request_id'), self._fence)
                return 200, edition.to_payload()
            if parts == ('handoff', 'permits'):
                wall_id = identifier(body.get('wall_id'), 'wall_id')
                sample_id = identifier(body.get('sample_id'), 'sample_id')
                permit = reserve_delivery_basis(path, wall_id, sample_id, body.get('side'),
                                                body.get('needs_seam'), self._fence,
                                                body.get('frozen_columns', ()))
                return 200, permit.to_payload()
        else:
            match parts:
                case ('walls', wall_id):
                    with closing(connect_edition_store(path)) as db:
                        return 200, get_wall(db, wall_id).to_payload()
                case ('proofs', proof_key):
                    if not proof_key.isascii() or not proof_key.isdecimal() or len(proof_key) > 19:
                        raise Problem(404, 'PROOF_NOT_FOUND', 'proof is not saved')
                    proof_id = int(proof_key)
                    if not 0 < proof_id <= 2**63 - 1:
                        raise Problem(404, 'PROOF_NOT_FOUND', 'proof is not saved')
                    with closing(connect_edition_store(path)) as db:
                        return 200, get_draft(db, proof_id).to_payload()
                case ('editions', wall_id) | ('handoff', 'basis', wall_id):
                    with closing(connect_edition_store(path)) as db:
                        return 200, read_delivery_basis(db, wall_id).to_payload()
                case ('editions', wall_id, edition_id):
                    with closing(connect_edition_store(path)) as db:
                        return 200, get_edition(db, wall_id, edition_id).to_payload()
        raise Problem(404, 'ROUTE_NOT_FOUND', 'unknown edition route')


def serve_edition(path, port=0, *, delivery_url=None):
    initialize_edition_store(path)
    server = loopback_server(EditionHandler, port)
    server.store_path = path
    server.delivery_url = delivery_url
    return server
