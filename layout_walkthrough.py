"""HTTP rehearsal for a one-column change in the mural paper seam."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import RemoteDisconnected
from unittest import defaultTestLoader, TextTestRunner
from unittest.mock import patch

from edition.http import EditionHandler
from tests.support import ServiceCase, TakeGate
from wire import json_text, request_json, resource


class NormalPaper(ServiceCase):
    def test_four_column_sample(self):
        self.first_edition(rows=("LABR",))
        self.open_sample()
        left = self.take("A", "left", "a-left")
        right = self.take("A", "right", "a-right")
        report = self.close_sample()
        self.assertEqual(left["panel"]["rows"], ["LA"])
        self.assertEqual(right["panel"]["rows"], ["ABR"])
        self.assertEqual(report["rows"], ["LABR"])
        self.assertEqual(report["takes"], {"left": left, "right": right})
        self.restart()
        self.assertEqual(self.archive(), report)


class LayoutRelease(ServiceCase):
    def layout(self, base, *, column=3, request_id="shift", status=200):
        return self.post(self.edition, "/layout-releases", {
            "wall_id": base["wall_id"], "base_id": base["edition_id"],
            "column": column, "request_id": request_id,
        }, status)

    @contextmanager
    def held(self, side, request_id):
        gate = self.gate = TakeGate(request_id)
        body = {"sample_id": "A", "side": side, "request_id": request_id}
        with ThreadPoolExecutor(max_workers=1) as worker:
            future = worker.submit(request_json, self.delivery, "/takes", body)
            try:
                self.assertTrue(gate.reached.wait(5), "take did not reach the gate")
                permit = gate.grant.permit_id
                self.unavailable_permits.add(permit)
                self.original(request_id, 202)
                yield permit, future
            finally:
                gate.resume.set()
                self.gate = None

    def finish(self, future, side, request_id):
        status, payload = future.result(timeout=10)
        if status == 202:
            return self.take("A", side, request_id)
        self.assertEqual(status, 200, payload)
        return payload

    def test_origins_and_originals(self):
        first = self.first_edition(rows=("LABR",))
        self.open_sample("A")
        self.open_sample("B")
        self.open_sample("C")
        self.take("C", "left", "c-left")
        self.take("C", "right", "c-right")
        old_report = self.close_sample("C")
        self.drop_ids.add("a-left")
        with self.assertRaises((RemoteDisconnected, ConnectionResetError)):
            request_json(self.delivery, "/takes", {"sample_id": "A", "side": "left", "request_id": "a-left"})
        left = self.original("a-left")
        prior = self.release(self.proof(first["edition_id"], [
            {"row": 1, "col": 4, "value": "Q"},
        ]), "change-right-before-shift")
        initial_sources = {"1": first["edition_id"], "2": first["edition_id"],
                           "3": prior["edition_id"], "4": prior["edition_id"]}
        route = EditionHandler.route
        lost = []

        def drop_layout_reply(handler, method, parts, body):
            response = route(handler, method, parts, body)
            if method == "POST" and parts == ("layout-releases",) and response[0] == 200:
                lost.append(response[1])
                return None
            return response

        with patch.object(EditionHandler, "route", drop_layout_reply):
            with self.assertRaises((RemoteDisconnected, ConnectionResetError)):
                self.layout(prior)
        self.assertEqual(len(lost), 1)
        self.restart()
        moved = self.layout(prior)
        self.assertEqual(moved, lost[0])
        self.assertEqual(moved["rows"], ["LABQ"])
        self.assertEqual(moved["geometry"]["seam"], [3, 3])
        self.assertEqual(moved["column_sources"], initial_sources)
        old_path = resource("/editions", "river", first["edition_id"])
        self.assertEqual(self.get(self.edition, old_path)["geometry"]["seam"], [2, 2])
        updated = self.release(self.proof(moved["edition_id"], [
            {"row": 1, "col": 3, "value": "X"},
        ]), "change-third")
        expected = {**initial_sources, "3": updated["edition_id"]}
        self.assertEqual(self.get(self.edition, "/editions/river")["column_sources"], expected)
        self.assertEqual(self.get(self.edition, resource("/editions", "river", moved["edition_id"]))["column_sources"], initial_sources)
        right = self.take("A", "right", "a-right")
        empty = self.take("B", "right", "b-right")["panel"]
        self.assertEqual(right["panel"]["rows"], ["AXQ"])
        self.assertEqual(right["panel"]["geometry"]["seam"], [2, 2])
        self.assertEqual(right["panel"]["column_sources"], {col: expected[col] for col in ("2", "3", "4")})
        self.assertEqual(empty["rows"], ["XQ"])
        self.assertEqual(empty["geometry"]["seam"], [3, 3])
        report = self.close_sample()
        self.assertEqual(report["rows"], ["LAXQ"])
        self.assertEqual(report["geometry"]["seam"], [2, 2])
        self.assertEqual(report["column_sources"], expected)
        self.assertEqual(report["takes"], {"left": left, "right": right})
        self.restart()
        self.assertEqual(self.original("a-left"), left)
        self.assertEqual(self.original("a-right"), right)
        self.assertEqual(self.archive(), report)
        self.assertEqual(self.archive("C"), old_report)
        self.assertEqual(self.layout(prior), moved)
        self.layout(prior, column=2, status=409)
        self.layout(updated, column=2, request_id="another-shift", status=409)
        print("LAYOUT_SCENARIO " + json_text({"old_order": report, "empty_order_right": empty}))

    def right_projection(self, publish_first):
        first = self.first_edition(rows=("LABR",))
        self.open_sample()
        self.take("A", "left", "a-left")
        moved = self.layout(first)
        proof = self.proof(moved["edition_id"], [{"row": 1, "col": 3, "value": "X"}])
        with self.held("right", "a-right") as (permit, future):
            self.release(proof, "change-third", 202)
            self.assertEqual(self.get(self.edition, "/editions/river")["edition_id"], moved["edition_id"])
            if publish_first:
                self.unavailable_permits.remove(permit)
                self.release(proof, "change-third")
        right = self.finish(future, "right", "a-right")
        if not publish_first:
            self.unavailable_permits.remove(permit)
            self.release(proof, "change-third")
        rows = ["AXR"] if publish_first else ["ABR"]
        self.assertEqual(right["panel"]["rows"], rows)
        self.assertEqual(self.original("a-right"), right)
        self.assertEqual(self.close_sample()["rows"], ["L" + rows[0]])

    def test_old_right_paper_first(self):
        self.right_projection(publish_first=False)

    def test_old_right_publication_first(self):
        self.right_projection(publish_first=True)

    def test_frozen_column_does_not_block(self):
        first = self.first_edition(rows=("LABR",))
        self.open_sample()
        self.take("A", "right", "a-right")
        moved = self.layout(first)
        proof = self.proof(moved["edition_id"], [{"row": 1, "col": 2, "value": "T"}])
        with self.held("left", "a-left") as (_, future):
            self.release(proof, "change-second")
        left = self.finish(future, "left", "a-left")["panel"]
        self.assertEqual(left["rows"], ["LA"])
        self.assertEqual(left["column_sources"]["2"], first["edition_id"])
        self.open_sample("B")
        self.assertEqual(self.take("B", "left", "b-left")["panel"]["rows"], ["LTB"])
        self.assertEqual(self.close_sample()["rows"], ["LABR"])

    def first_take_order(self, publish_first):
        first = self.first_edition(rows=("LABR",))
        self.open_sample()
        with self.held("left", "a-left") as (permit, future):
            self.layout(first, status=202)
            self.assertEqual(self.get(self.edition, "/editions/river")["edition_id"], first["edition_id"])
            if publish_first:
                self.unavailable_permits.remove(permit)
                self.layout(first)
        left = self.finish(future, "left", "a-left")
        if not publish_first:
            self.unavailable_permits.remove(permit)
            self.layout(first)
        seam = [3, 3] if publish_first else [2, 2]
        self.assertEqual(left["panel"]["rows"], ["LAB"] if publish_first else ["LA"])
        right = self.take("A", "right", "a-right")
        self.assertEqual(left["panel"]["geometry"]["seam"], seam)
        self.assertEqual(right["panel"]["geometry"]["seam"], seam)
        self.assertEqual(self.close_sample()["rows"], ["LABR"])

    def test_first_paper_precedes_shift(self):
        self.first_take_order(publish_first=False)

    def test_shift_precedes_first_paper(self):
        self.first_take_order(publish_first=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="run the unchanged paper workflow")
    args = parser.parse_args()
    case = NormalPaper if args.baseline else LayoutRelease
    suite = defaultTestLoader.loadTestsFromTestCase(case)
    return 0 if TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
