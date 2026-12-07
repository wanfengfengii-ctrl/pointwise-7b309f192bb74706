from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from unittest import TestCase

from demo import running_services
from wire import request_json, resource


class TakeGate:
    def __init__(self, request_id):
        self.request_id = request_id
        self.reached = Event()
        self.resume = Event()
        self.grant = None
        self._lock = Lock()

    def before_take(self, receipt, grant):
        if receipt.request_id != self.request_id:
            return
        with self._lock:
            if self.reached.is_set():
                return
            self.grant = grant
            self.reached.set()
        if not self.resume.wait(12):
            raise TimeoutError('test did not release the take gate')


class ServiceCase(TestCase):
    def setUp(self):
        lifetime = ExitStack()
        self.addCleanup(lifetime.close)
        directory = lifetime.enter_context(TemporaryDirectory(prefix='mural-test-'))
        self.directory = Path(directory)
        self.services = lifetime.enter_context(ExitStack())
        self.gate = None
        self.drop_ids = set()
        self.unavailable_permits = set()
        self.observed_permits = {}
        self.restart()

    def restart(self):
        self.services.close()
        self.edition, self.delivery = self.services.enter_context(running_services(
            self.directory, before_take=self._before_take, drop_reply=self._drop_reply,
            fence_available=self._fence_available,
        ))

    def _before_take(self, receipt, grant):
        self.observed_permits[receipt.request_id] = grant.permit_id
        if self.gate is not None:
            self.gate.before_take(receipt, grant)

    def _drop_reply(self, receipt):
        if receipt.request_id in self.drop_ids:
            self.drop_ids.remove(receipt.request_id)
            return True
        return False

    def _fence_available(self, permit_id):
        return permit_id not in self.unavailable_permits

    def post(self, base, path, body, status=200):
        actual, result = request_json(base, path, body)
        self.assertEqual(actual, status, (path, result))
        return result

    def get(self, base, path, status=200):
        actual, result = request_json(base, path)
        self.assertEqual(actual, status, (path, result))
        return result

    def wall(self, wall_id='river', rows=('LSR',), seam=(2, 2)):
        return self.post(self.edition, '/walls', {'wall_id': wall_id, 'rows': list(rows), 'seam': list(seam)})

    def proof(self, base, edits, wall_id='river', status=200):
        return self.post(self.edition, '/proofs', {'wall_id': wall_id, 'base_id': base, 'edits': edits}, status)

    def release(self, proof, request_id, status=200):
        return self.post(self.edition, '/editions', {'wall_id': proof['wall_id'], 'proof_id': proof['proof_id'],
                                                     'request_id': request_id}, status)

    def first_edition(self, wall_id='river', rows=('LSR',), seam=(2, 2)):
        wall = self.wall(wall_id, rows, seam)
        draft = self.proof(wall['base_id'], [], wall_id)
        return self.release(draft, f'{wall_id}-publish-0')

    def correction(self, edition, *, seam='T', right='U'):
        edits = [{'row': 1, 'col': 2, 'value': seam}, {'row': 1, 'col': 3, 'value': right}]
        return self.proof(edition['edition_id'], edits, edition['wall_id'])

    def open_sample(self, sample='A', wall_id='river', status=200):
        return self.post(self.delivery, '/samples', {'sample_id': sample, 'wall_id': wall_id}, status)

    def take(self, sample, side, request_id, status=200):
        return self.post(self.delivery, '/takes', {'sample_id': sample, 'side': side,
                                                  'request_id': request_id}, status)

    def original(self, request_id, status=200):
        return self.get(self.delivery, resource('/takes', request_id), status)

    def close_sample(self, sample='A', status=200):
        return self.post(self.delivery, '/closings', {'sample_id': sample}, status)

    def archive(self, sample='A', status=200):
        return self.get(self.delivery, resource('/closings', sample), status)
