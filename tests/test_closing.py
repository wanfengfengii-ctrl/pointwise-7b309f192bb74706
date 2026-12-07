from dataclasses import replace

from art.grid import parse_grid
from delivery.receipts import TakeReceipt, bind_take_request, find_take_request, save_take_receipt
from delivery.render import render_side
from delivery.store import delivery_transaction
from demo import run_demo
from tests.support import ServiceCase


class ClosingTests(ServiceCase):
    def test_missing_side_then_complete(self):
        self.first_edition()
        self.open_sample()
        left = self.take('A', 'left', 'left')
        self.assertEqual(self.close_sample(status=409)['error'], 'INCOMPLETE_SAMPLE')
        self.assertEqual(self.archive(status=404)['error'], 'CLOSING_NOT_FOUND')
        right = self.take('A', 'right', 'right')
        completed = self.close_sample()
        self.assertEqual(completed['rows'], ['LSR'])
        self.assertEqual(completed['takes'], {'left': left, 'right': right})
        self.assertEqual(self.archive(), completed)

    def test_multi_column_seam(self):
        self.first_edition(rows=('ABCDE', 'FGHIJ'), seam=(2, 3))
        self.open_sample()
        right = self.take('A', 'right', 'right')
        self.assertEqual(right['panel']['rows'], ['BCDE', 'GHIJ'])
        self.assertEqual(self.close_sample(status=409)['error'], 'INCOMPLETE_SAMPLE')
        self.assertEqual(self.archive(status=404)['error'], 'CLOSING_NOT_FOUND')
        left = self.take('A', 'left', 'left')
        self.assertEqual(left['panel']['rows'], ['ABC', 'FGH'])
        report = self.close_sample()
        self.assertEqual(report['rows'], ['ABCDE', 'FGHIJ'])
        self.assertEqual(report['takes'], {'left': left, 'right': right})

    def test_conflicting_seam(self):
        self.first_edition()
        for sample, row, source in (('bad-grid', 'LTR', 'river:E0'), ('bad-source', 'LSR', 'river:E1')):
            with self.subTest(sample=sample):
                self.open_sample(sample)
                self.take(sample, 'left', f'{sample}-left')
                # Supply two valid coordinate covers with an inconsistent seam to the real closing service.
                with delivery_transaction(self.directory / 'delivery.sqlite3') as db:
                    left = find_take_request(db, f'{sample}-left')
                    right_panel = render_side('river', 'right', left.panel.geometry, parse_grid([row]),
                                              {'seam': source, 'right': 'river:E0'})
                    request = bind_take_request(db, f'{sample}-right', sample, 'right')
                    save_take_receipt(db, replace(request, panel=right_panel))
                self.assertEqual(self.close_sample(sample, 409)['error'], 'SAMPLE_SEAM_MISMATCH')
                self.assertEqual(self.archive(sample, 404)['error'], 'CLOSING_NOT_FOUND')

    def test_archive_after_new_edition(self):
        first = self.first_edition()
        self.open_sample()
        left = self.take('A', 'left', 'left')
        second = self.release(self.correction(first), 'first-correction')
        right = self.take('A', 'right', 'right')
        old_report = self.close_sample()
        self.assertEqual(old_report['rows'], ['LSU'])
        self.assertEqual(old_report['sources'], {'left': 'river:E0', 'seam': 'river:E0', 'right': 'river:E1'})
        self.assertEqual(old_report['takes'], {'left': left, 'right': right})
        next_proof = self.proof(second['edition_id'], [{'row': 1, 'col': 2, 'value': 'V'}])
        self.assertEqual(self.release(next_proof, 'second-correction')['rows'], ['LVU'])
        self.restart()
        self.restart()
        self.assertEqual(self.close_sample(), old_report)
        self.assertEqual(self.archive(), old_report)
        self.assertEqual(self.original('left'), left)
        self.assertEqual(self.original('right'), right)
        self.open_sample('new')
        new = self.take('new', 'right', 'new-right')['panel']
        self.assertEqual(new['rows'], ['VU'])
        self.assertEqual(new['sources'], {'seam': 'river:E2', 'right': 'river:E1'})

    def test_repeated_demo_preserves_later_user_release(self):
        first_report = run_demo(self.edition, self.delivery, trace=False)
        current = self.get(self.edition, '/editions/demo-wall')
        proof = self.proof(current['edition_id'], [{'row': 1, 'col': 1, 'value': 'K'}], 'demo-wall')
        later = self.release(proof, 'user-correction')
        self.restart()
        self.assertEqual(run_demo(self.edition, self.delivery, trace=False), first_report)
        self.assertEqual(self.get(self.edition, '/editions/demo-wall')['edition_id'], later['edition_id'])
        self.open_sample('current', 'demo-wall')
        self.assertEqual(self.take('current', 'left', 'current-left')['panel']['rows'], ['KT'])
