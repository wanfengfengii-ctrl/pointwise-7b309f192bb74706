from wire import resource
from tests.support import ServiceCase


class ProofTests(ServiceCase):
    def test_first_release(self):
        wall = self.wall()
        self.assertEqual(wall['sides'], {'left': [1, 2], 'right': [2, 3]})
        self.assertEqual(wall['base_id'], 'base:river')
        draft = self.proof(wall['base_id'], [])
        self.assertEqual(draft['preview'], {'changes': [], 'affected_regions': []})
        self.assertEqual(self.get(self.edition, resource('/proofs', draft['proof_id'])), draft)
        edition = self.release(draft, 'first')
        self.assertEqual(edition['rows'], ['LSR'])
        self.assertEqual(edition['sources'], {'left': 'river:E0', 'seam': 'river:E0', 'right': 'river:E0'})
        self.assertEqual(self.open_sample()['available'], ['left', 'right'])

    def test_empty_preview(self):
        wall = self.wall()
        empty = self.proof(wall['base_id'], [])
        original_value = {'row': 1, 'col': 3, 'value': 'R'}
        unchanged = self.proof(wall['base_id'], [original_value, original_value])
        self.assertEqual(unchanged['edits'], [original_value])
        self.assertEqual(empty['preview'], {'changes': [], 'affected_regions': []})
        self.assertEqual(unchanged['preview'], empty['preview'])
        first = self.release(unchanged, 'first')
        second = self.release(self.proof(first['edition_id'], [original_value]), 'empty-correction')
        self.assertEqual(second['number'], 1)
        self.assertEqual(second['rows'], ['LSR'])
        self.assertEqual(second['sources'], {'left': 'river:E0', 'seam': 'river:E0', 'right': 'river:E0'})

    def test_conflicting_edits(self):
        wall = self.wall()
        edits = [{'row': 1, 'col': 2, 'value': value} for value in ('T', 'X')]
        for conflict in (edits, list(reversed(edits))):
            rejected = self.proof(wall['base_id'], conflict, status=400)
            self.assertEqual(rejected['error'], 'CONFLICTING_EDITS')
            self.assertNotIn('proof_id', rejected)
        outside = self.proof(wall['base_id'], [{'row': 1, 'col': 4, 'value': 'Q'}], status=400)
        self.assertEqual(outside['error'], 'CELL_OUT_OF_BOUNDS')
        self.assertEqual(self.get(self.edition, '/proofs/1', 404)['error'], 'PROOF_NOT_FOUND')
        valid = self.proof(wall['base_id'], [edits[0]])
        self.assertEqual(valid['preview'], {
            'changes': [{'row': 1, 'col': 2, 'old': 'S', 'new': 'T', 'region': 'seam'}],
            'affected_regions': ['seam'],
        })
        self.assertEqual(self.release(valid, 'valid')['rows'], ['LTR'])

    def test_reject_outside_seam(self):
        for seam in ([0, 2], [3, 2], [2, 4]):
            rejected = self.post(self.edition, '/walls', {'wall_id': 'bad', 'rows': ['LSR'], 'seam': seam}, 400)
            self.assertEqual(rejected['error'], 'INVALID_SEAM')
        self.assertEqual(self.get(self.edition, '/walls/bad', 404)['error'], 'WALL_NOT_FOUND')
        self.assertEqual(self.open_sample('bad-sample', 'bad', 404)['error'], 'WALL_NOT_FOUND')
        self.assertEqual(self.proof('base:bad', [], 'bad', 404)['error'], 'WALL_NOT_FOUND')
        invalid = self.post(self.edition, '/walls', {'wall_id': 'ragged', 'rows': ['LSR', 'L'], 'seam': [2, 2]}, 400)
        self.assertEqual(invalid['error'], 'INVALID_GRID')

    def test_upper_seam_bound(self):
        wall = self.wall('edge', rows=(' L ',), seam=(2, 3))
        self.assertEqual(wall['sides'], {'left': [1, 3], 'right': [2, 3]})
        self.assertEqual(self.wall('edge', rows=(' L ',), seam=(2, 3)), wall)
        conflict = self.post(self.edition, '/walls', {'wall_id': 'edge', 'rows': [' XL'], 'seam': [2, 3]}, 409)
        self.assertEqual(conflict['error'], 'WALL_ID_CONFLICT')
        proof = self.proof(wall['base_id'], [], 'edge')
        edition = self.release(proof, 'edge-first')
        self.assertEqual(edition['sources'], {'left': 'edge:E0', 'seam': 'edge:E0'})
        self.open_sample('edge-sample', 'edge')
        right = self.take('edge-sample', 'right', 'edge-right')['panel']
        self.assertEqual(right['rows'], ['L '])
        self.assertEqual(right['sources'], {'seam': 'edge:E0'})

    def test_stale_draft(self):
        first = self.first_edition()
        left = self.proof(first['edition_id'], [{'row': 1, 'col': 1, 'value': 'P'}])
        right = self.proof(first['edition_id'], [{'row': 1, 'col': 3, 'value': 'Q'}])
        second = self.release(left, 'second')
        self.assertEqual(self.release(right, 'stale', 409)['error'], 'STALE_PROOF')
        self.assertEqual(self.get(self.edition, '/editions/river')['edition_id'], second['edition_id'])
        self.assertEqual(self.get(self.edition, resource('/editions', 'river', first['edition_id'])), first)
        self.assertEqual(self.proof(first['edition_id'], [], 'river')['preview']['changes'], [])
        self.open_sample()
        self.assertEqual(self.take('A', 'left', 'a-left')['panel']['rows'], ['PS'])

    def test_release_replay(self):
        wall = self.wall()
        first_proof = self.proof(wall['base_id'], [])
        first = self.release(first_proof, 'first')
        second_proof = self.correction(first)
        second = self.release(second_proof, 'second')
        self.restart()
        self.assertEqual(self.release(first_proof, 'first'), first)
        self.assertEqual(self.release(second_proof, 'first', 409)['error'], 'RELEASE_ID_CONFLICT')
        self.assertEqual(self.get(self.edition, '/editions/river')['rows'], ['LTU'])
        self.assertEqual(self.release(second_proof, 'second'), second)
