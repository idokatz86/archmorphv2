import io
from collections import Counter
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from run import ENDPOINT, Report, post_check, random_cases, run
from solver import agrees

CASE = {
    "name": "sample",
    "cloud": "aws",
    "nodes": {"a": {}, "b": {}},
    "links": [["a", "unknown", "b"]],
    "checks": [
        {
            "promise": {"kind": "never_reaches", "source": "a", "target": "b"},
            "answer": {"status": "cannot_tell", "missing": [["a", "b"]]},
        }
    ],
}


class RunnerTests(TestCase):
    def test_absent_route_is_an_error_not_an_answer(self):
        with (
            patch("run.load", return_value=[CASE]) as load,
            redirect_stdout(io.StringIO()) as output,
        ):
            result = run(TestClient(FastAPI()), exam=False)
        self.assertEqual(result, 1)
        self.assertIn(f"POST {ENDPOINT} is not available (HTTP 404)", output.getvalue())
        load.assert_called_once_with("practice")

    def test_practice_only_and_wrong_holds_reported_first(self):
        app = FastAPI()

        @app.post(ENDPOINT)
        def incorrect_checker() -> dict[str, str]:
            return {"status": "holds"}

        with (
            patch("run.load", return_value=[CASE]) as load,
            patch("run.random_cases", return_value=iter(())),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(run(TestClient(app), exam=False), 1)
        self.assertEqual(output.getvalue().splitlines()[0], 'Wrong "holds": 1')
        load.assert_called_once_with("practice")

    def test_wire_payload_does_not_send_the_key(self):
        app = FastAPI()
        requests = []

        @app.post(ENDPOINT)
        def checker(body: dict) -> dict:
            requests.append(body)
            return {"status": "cannot_tell", "missing": [["a", "b"]]}

        check = CASE["checks"][0]
        result = post_check(TestClient(app), CASE, check["promise"])
        self.assertTrue(agrees(check["answer"], result, check["promise"]))
        self.assertEqual(set(requests[0]), {"graph", "promise"})
        self.assertEqual(requests[0]["graph"]["connections"][0]["kind"], "unknown")

    def test_exam_threshold_requires_no_wrong_holds_in_either_key(self):
        report = Report(totals=Counter(practice=48, exam=24), correct=Counter(exam=22))
        self.assertTrue(report.exam_passed())
        report.correct["exam"] = 21
        self.assertFalse(report.exam_passed())
        report.correct["exam"] = 22
        for split in ("practice", "exam"):
            report.false_holds[split] = 1
            self.assertFalse(report.exam_passed())
            report.false_holds[split] = 0

    def test_random_systems_repeat_and_cover_all_rules_and_verdicts(self):
        cases = list(random_cases())
        self.assertEqual(len(cases), 1000)
        self.assertEqual(cases, list(random_cases()))
        checks = [check for case in cases for check in case["checks"]]
        self.assertEqual(
            {check["promise"]["kind"] for check in checks},
            {"never_reaches", "only_with_approval", "never_carries_out", "keeps_working"},
        )
        self.assertEqual(
            {check["answers"][0]["status"] for check in checks},
            {"holds", "broken", "cannot_tell"},
        )

    def test_carry_out_needs_shortest_paths_to_both_goals(self):
        promise = {"kind": "never_carries_out", "data": "data", "exit": "exit"}
        expected = {
            "status": "broken",
            "paths": [["a", "data"], ["a", "b", "exit"], ["a", "c", "exit"]],
        }
        for paths, right in (
            ([["a", "data"], ["a", "c", "exit"]], True),
            ([["a", "data"]], False),
            ([["a", "data"], ["a", "b", "c", "exit"]], False),
        ):
            self.assertEqual(agrees(expected, {"status": "broken", "paths": paths}, promise), right)
