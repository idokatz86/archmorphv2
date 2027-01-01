import io
from collections import Counter
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from run import ENDPOINT, Report, post_check, random_cases, read, run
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
    def test_an_unknown_answer_is_an_error_and_a_region_gap_stays_a_region_gap(self):
        promise = {"kind": "keeps_working", "target": "a", "failure": {"type": "any_zone"}}
        with self.assertRaises(ValueError):
            read({"answer": "perhaps"}, promise, {})
        fact = "The region of this part is not known, and an Azure zone is only known with it."
        answer = {"answer": "cannot_tell", "missing": [{"node_id": "b", "fact": fact}]}
        self.assertEqual(read(answer, promise, {})["missing"], [["b", "region"]])

    def test_absent_route_is_an_error_not_an_answer(self):
        client = Mock(spec=TestClient)
        client.post.return_value.status_code = 404
        with (
            patch("run.load", return_value=[CASE]) as load,
            redirect_stdout(io.StringIO()) as output,
        ):
            result = run(client, exam=False)
        self.assertEqual(result, 1)
        self.assertIn(f"POST {ENDPOINT} is not available (HTTP 404)", output.getvalue())
        load.assert_called_once_with("practice")

    def test_practice_only_and_wrong_holds_reported_first(self):
        client = Mock(spec=TestClient)
        response = client.post.return_value
        response.status_code = 200
        response.json.return_value = {"answers": [{"answer": "holds"}]}

        with (
            patch("run.load", return_value=[CASE]) as load,
            patch("run.random_cases", return_value=iter(())),
            redirect_stdout(io.StringIO()) as output,
        ):
            self.assertEqual(run(client, exam=False), 1)
        self.assertEqual(output.getvalue().splitlines()[0], 'Wrong "holds": 1')
        load.assert_called_once_with("practice")

    def test_wire_payload_does_not_send_the_key(self):
        client = Mock(spec=TestClient)
        response = client.post.return_value
        response.status_code = 200
        response.json.return_value = {"answers": [{"answer": "holds"}]}
        check = CASE["checks"][0]
        post_check(client, CASE, check["promise"])
        client.post.assert_called_once()
        request = client.post.call_args.kwargs["json"]
        self.assertEqual(set(request), {"graph", "promises"})
        self.assertEqual(
            request["promises"],
            [{"id": "promise", "kind": "never_reaches", "sources": ["a"], "targets": ["b"]}],
        )
        self.assertEqual(request["graph"]["connections"][0]["kind"], "unknown")

    def test_response_link_id_maps_to_missing_fact(self):
        client = Mock(spec=TestClient)
        response = client.post.return_value
        response.status_code = 200
        response.json.return_value = {
            "answers": [{"answer": "cannot_tell", "missing": [{"link_id": "link:0"}]}]
        }
        check = CASE["checks"][0]
        result = post_check(client, CASE, check["promise"])
        self.assertTrue(agrees(check["answer"], result, check["promise"]))

    def test_adapter_reverses_cutoff_path(self):
        client = Mock(spec=TestClient)
        response = client.post.return_value
        response.status_code = 200
        response.json.return_value = {
            "answers": [
                {"answer": "broken", "status": "unreachable", "ways": [{"path": ["a", "b"]}]}
            ]
        }
        promise = {
            "kind": "keeps_working",
            "target": "b",
            "failure": {"type": "node", "value": "a"},
        }
        self.assertEqual(
            post_check(client, CASE, promise),
            {"status": "broken", "paths": [["b", "a"]], "reached": False},
        )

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


class RandomCaseTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = list(random_cases())

    def test_random_systems_repeat(self):
        self.assertEqual(len(self.cases), 1000)
        self.assertEqual(self.cases, list(random_cases()))

    def test_random_systems_cover_all_promise_kinds_and_verdicts(self):
        checks = [check for case in self.cases for check in case["checks"]]
        self.assertEqual(
            {check["promise"]["kind"] for check in checks},
            {"never_reaches", "only_with_approval", "never_carries_out", "keeps_working"},
        )
        self.assertEqual(
            {check["answers"][0]["status"] for check in checks},
            {"holds", "broken", "cannot_tell"},
        )

    def test_random_systems_cap_unknown_link_count(self):
        for case in self.cases:
            self.assertLessEqual(sum(kind == "unknown" for _, kind, _ in case["links"]), 4)

    def test_random_zone_losses_are_named_in_the_design(self):
        for case in self.cases:
            loss = case["checks"][1]["promise"]["failure"]
            zones = {zone for fields in case["nodes"].values() for zone in fields["zones"]}
            with self.subTest(case=case["name"]):
                if not zones:
                    self.assertNotIn(loss["type"], {"zone", "any_zone"})
                elif loss["type"] == "zone":
                    self.assertIn(loss["value"], zones)

    def test_random_azure_bare_zone_losses_have_one_known_region(self):
        for case in self.cases:
            loss = case["checks"][1]["promise"]["failure"]
            if case["cloud"] == "azure" and loss["type"] == "zone":
                self.assertEqual(
                    {fields["region"] for fields in case["nodes"].values() if fields["zones"]},
                    {"westeurope"},
                )
