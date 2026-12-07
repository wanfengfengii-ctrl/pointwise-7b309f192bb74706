from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

from tests.support import ServiceCase, TakeGate
from wire import request_json


class SampleTests(ServiceCase):
    def test_right_first(self):
        self.first_edition()
        self.assertEqual(self.open_sample()['status'], 'open')
        right = self.take('A', 'right', 'right-first')
        self.assertEqual(right['panel']['rows'], ['SR'])
        self.assertEqual(right['panel']['first_col'], 2)
        self.assertEqual(self.open_sample()['available'], ['left'])
        self.assertEqual(self.take('A', 'right', 'new-right', 409)['error'], 'SIDE_REQUEST_EXISTS')
        left = self.take('A', 'left', 'left-second')
        self.assertEqual(left['panel']['rows'], ['LS'])
        self.assertEqual(self.original('right-first'), right)
        self.assertEqual(self.original('left-second'), left)
        self.assertNotEqual(left['receipt_id'], right['receipt_id'])
        self.assertEqual(self.open_sample()['available'], [])
        self.assertEqual(self.original('new-right', 404)['error'], 'TAKE_NOT_FOUND')
        other = self.first_edition('other')
        self.assertEqual(other['wall_id'], 'other')
        self.assertEqual(self.open_sample('A', 'other', 409)['error'], 'SAMPLE_ID_CONFLICT')
        self.assertEqual(self.close_sample()['rows'], ['LSR'])

    def test_edition_before_first_take(self):
        first = self.first_edition()
        self.open_sample()
        proof = self.correction(first)
        self.assertEqual(proof['preview']['changes'], [
            {'row': 1, 'col': 2, 'old': 'S', 'new': 'T', 'region': 'seam'},
            {'row': 1, 'col': 3, 'old': 'R', 'new': 'U', 'region': 'right'},
        ])
        self.release(proof, 'correction')
        right = self.take('A', 'right', 'late-right')['panel']
        self.assertEqual(right['rows'], ['TU'])
        self.assertEqual(right['sources'], {'seam': 'river:E1', 'right': 'river:E1'})

    def test_unchanged_region_origin(self):
        first = self.first_edition()
        self.open_sample()
        draft = self.proof(first['edition_id'], [{'row': 1, 'col': 2, 'value': 'T'}])
        self.assertEqual(draft['preview']['affected_regions'], ['seam'])
        self.release(draft, 'seam-only')
        right = self.take('A', 'right', 'after-seam')['panel']
        self.assertEqual(right['rows'], ['TR'])
        self.assertEqual(right['sources'], {'seam': 'river:E1', 'right': 'river:E0'})

    def test_lost_take_reply_then_correction(self):
        first = self.first_edition()
        self.open_sample('A')
        self.open_sample('B')
        self.drop_ids.add('a-left')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.delivery, '/takes', {'sample_id': 'A', 'side': 'left', 'request_id': 'a-left'})
        original = self.original('a-left')
        self.assertEqual(original['receipt_id'], 'take:a-left')
        self.assertEqual(original['panel']['rows'], ['LS'])
        self.assertEqual(original['panel']['sources'], {'left': 'river:E0', 'seam': 'river:E0'})
        self.release(self.correction(first), 'correction')
        self.restart()
        self.assertEqual(self.original('a-left'), original)
        self.assertEqual(self.take('A', 'left', 'a-left'), original)
        self.assertEqual(self.take('A', 'right', 'a-left', 409)['error'], 'TAKE_ID_CONFLICT')
        self.assertEqual(self.take('B', 'left', 'a-left', 409)['error'], 'TAKE_ID_CONFLICT')
        self.assertEqual(self.open_sample('A')['available'], ['right'])
        self.assertEqual(self.open_sample('B')['available'], ['left', 'right'])
        right = self.take('A', 'right', 'a-right')
        self.assertEqual(right['panel']['rows'], ['SU'], 'SAMPLE_SEAM_MISMATCH')
        self.assertEqual(right['panel']['sources'], {'seam': 'river:E0', 'right': 'river:E1'})
        new = self.take('B', 'right', 'b-right')['panel']
        self.assertEqual(new['rows'], ['TU'])
        self.assertEqual(new['sources'], {'seam': 'river:E1', 'right': 'river:E1'})
        self.open_sample('C')
        self.assertEqual(self.take('C', 'right', 'c-right')['panel']['rows'], ['TU'])
        report = self.close_sample()
        self.assertEqual(report['rows'], ['LSU'])
        self.assertEqual(report['takes'], {'left': original, 'right': right})

    def test_correction_first_in_flight(self):
        first = self.first_edition()
        self.open_sample()
        proof = self.correction(first)
        gate = self.gate = TakeGate('held-right')
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(self.take, 'A', 'right', 'held-right')
            try:
                self.assertTrue(gate.reached.wait(5), 'take did not reach the pre-commit gate')
                self.assertEqual(gate.grant.snapshot.grid.rows, ('LSR',))
                self.assertEqual(self.original('held-right', 202)['status'], 'pending')
                self.assertEqual(self.open_sample()['available'], ['left', 'right'])
                self.assertEqual(self.release(proof, 'correction')['rows'], ['LTU'])
            finally:
                gate.resume.set()
            right = future.result(timeout=10)['panel']
        self.assertEqual(right['rows'], ['TU'])
        self.assertEqual(right['sources'], {'seam': 'river:E1', 'right': 'river:E1'})
        self.assertEqual(self.take('A', 'left', 'held-left')['panel']['rows'], ['LT'])
        self.assertEqual(self.close_sample()['rows'], ['LTU'])

    def test_pending_isolation(self):
        first = self.first_edition()
        self.open_sample('A')
        self.open_sample('B')
        proof = self.correction(first)
        gate = self.gate = TakeGate('a-held')
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(self.take, 'A', 'right', 'a-held')
            try:
                self.assertTrue(gate.reached.wait(5), 'take did not reach the pre-commit gate')
                permit_id = gate.grant.permit_id
                self.unavailable_permits.add(permit_id)
                pending_release = self.release(proof, 'correction', 202)
                self.assertEqual(pending_release['request_id'], 'correction')
                self.assertEqual(self.get(self.edition, '/editions/river')['edition_id'], 'river:E0')
                pending_take = self.take('A', 'right', 'a-held', 202)
                self.assertEqual(self.original('a-held', 202), pending_take)
                self.assertEqual(self.take('A', 'left', 'a-held', 409)['error'], 'TAKE_ID_CONFLICT')
                self.assertEqual(self.open_sample('A')['available'], ['left', 'right'])
                self.assertEqual(self.close_sample('A', 409)['error'], 'INCOMPLETE_SAMPLE')
                self.assertEqual(self.take('B', 'right', 'b-right')['panel']['rows'], ['SR'])
                self.assertEqual(self.take('B', 'left', 'b-left')['panel']['rows'], ['LS'])
                self.assertEqual(self.close_sample('B')['rows'], ['LSR'])
                self.unavailable_permits.remove(permit_id)
                self.assertEqual(self.release(proof, 'correction')['edition_id'], 'river:E1')
            finally:
                gate.resume.set()
            self.assertEqual(future.result(timeout=10)['panel']['rows'], ['TU'])
        self.assertEqual(self.original('a-held')['status'], 'delivered')

    def test_committed_receipt_when_fence_is_unavailable(self):
        first = self.first_edition()
        self.open_sample('A')
        self.open_sample('B')
        self.drop_ids.add('a-left')
        with self.assertRaises(RemoteDisconnected):
            request_json(self.delivery, '/takes', {'sample_id': 'A', 'side': 'left', 'request_id': 'a-left'})
        original = self.original('a-left')
        permit_id = self.observed_permits['a-left']
        self.unavailable_permits.add(permit_id)
        proof = self.correction(first)
        self.assertEqual(self.release(proof, 'correction', 202)['status'], 'pending')
        self.assertEqual(self.get(self.edition, '/editions/river')['rows'], ['LSR'])
        self.assertEqual(self.take('A', 'left', 'a-left'), original)
        self.assertEqual(self.take('A', 'right', 'a-right', 202)['status'], 'pending')
        self.assertEqual(self.take('B', 'right', 'b-right')['panel']['rows'], ['SR'])
        self.restart()
        self.assertEqual(self.original('a-right', 202)['status'], 'pending')
        self.unavailable_permits.remove(permit_id)
        self.assertEqual(self.release(proof, 'correction')['edition_id'], 'river:E1')
        self.assertEqual(self.take('A', 'right', 'a-right')['panel']['rows'], ['SU'])
        self.assertEqual(self.original('a-left'), original)
