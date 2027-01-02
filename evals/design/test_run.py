"""Offline runner tests; synthetic responses are not evidence of model quality."""

import io
import json
import logging
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, call, patch

import run
from httpx import Response


def graph(*kinds, links=(), questions=("A real question?",)):
    return {
        "nodes": [{"id": str(i), "name": str(i), "kind": kind} for i, kind in enumerate(kinds)],
        "connections": [
            {"source": str(src), "target": str(dst), "kind": kind} for src, dst, kind in links
        ],
        "design": {"questions": list(questions), "summary": "Example"},
    }


def linked_graph(*kinds):
    return graph(*kinds, links=[(i, i + 1, "needs") for i in range(len(kinds) - 1)])


class CheckTests(unittest.TestCase):
    def test_one_part_needs_no_self_link(self):
        self.assertEqual(run.check({"needs": {}}, graph("aws_s3_bucket")), [])

    def test_two_unlinked_parts_are_still_wrong(self):
        self.assertEqual(
            run.check({"needs": {}}, graph("aws_s3_bucket", "aws_lambda_function")),
            ["not linked: 0", "not linked: 1"],
        )

    def test_direct_copy_only_accepts_an_actual_transfer_in_the_right_direction(self):
        requirement = {
            "needs": {"copy": ["azurerm_data_factory"]},
            "direct": {"copy": [["archmorph_on_premises"], ["azurerm_storage_account"]]},
        }
        kinds = ("archmorph_on_premises", "azurerm_storage_account")
        self.assertEqual(run.check(requirement, graph(*kinds, links=[(0, 1, "sends_to")])), [])
        self.assertEqual(
            run.check(requirement, graph(*kinds, links=[(1, 0, "sends_to")])), ["no copy"]
        )
        self.assertEqual(
            run.check(requirement, graph(*kinds, links=[(0, 1, "needs")])), ["no copy"]
        )
        via_app = graph(
            *kinds, "azurerm_linux_web_app", links=[(0, 2, "sends_to"), (2, 1, "sends_to")]
        )
        self.assertEqual(run.check(requirement, via_app), ["no copy"])

    def test_region_gate_applies_to_data_not_external_actors(self):
        case = {"needs": {"database": ["google_bigquery_dataset"]}, "region": "local"}
        design = graph("archmorph_external", "google_bigquery_dataset", links=[(0, 1, "sends_to")])
        design["nodes"][0]["region"] = "somewhere-else"
        design["nodes"][1]["region"] = "local"
        self.assertEqual(run.check(case, design), [])
        design["nodes"][1]["region"] = "somewhere-else"
        self.assertEqual(run.check(case, design), ["1 is in somewhere-else, not in local"])

    def test_questions_optional_requires_an_explicit_exception(self):
        design = graph("aws_s3_bucket", questions=())
        self.assertEqual(run.check({"needs": {}}, design), ["no questions"])
        self.assertEqual(run.check({"needs": {}, "questions_optional": True}, design), [])

    def test_validation_rejects_unknown_exclusions_and_wrong_slack(self):
        self.assertEqual(
            len(run.rubric_errors({"fixture": {"needs": {}, "avoid": ["made_up"]}})), 1
        )
        self.assertEqual(
            len(run.rubric_errors({"fixture": {"needs": {}, "smallest": [], "most": 3}})), 1
        )

    def test_validation_checks_embedded_types_and_patterns(self):
        case = {"needs": {"policy": ["aws_iam_policy"]}, "embedded": {"policy": {"made_up": "["}}}
        self.assertEqual(
            run.rubric_errors({"fixture": case}),
            [
                "fixture: unknown types: ['made_up']",
                "fixture: invalid embedded evidence pattern",
            ],
        )

    def test_only_external_and_on_premises_are_exempt_from_owner_size(self):
        design = linked_graph(
            "archmorph_external", "archmorph_on_premises", "archmorph_agent_identity"
        )
        case = {"needs": {}, "most": 1}
        self.assertEqual(run.check(case, design), [])
        self.assertEqual(run.check(case, design, strict=True), ["3 parts"])
        self.assertEqual(run.check(case | {"most": 0}, design), ["1 built parts"])

    def test_platform_limits_apply_at_exact_boundaries(self):
        for after_change, allowed in ((False, 20), (True, 22)):
            with self.subTest(after_change=after_change):
                at_limit = linked_graph(*(["aws_s3_bucket"] * allowed), "archmorph_on_premises")
                over_limit = linked_graph(*(["aws_s3_bucket"] * (allowed + 1)))
                self.assertEqual(
                    run.check(
                        {"needs": {}, "most": 1, "platform": True},
                        at_limit,
                        after_change=after_change,
                    ),
                    [],
                )
                self.assertEqual(
                    run.check(
                        {"needs": {}, "most": 28, "platform": True},
                        over_limit,
                        after_change=after_change,
                    ),
                    [f"{allowed + 1} built parts"],
                )
                self.assertEqual(
                    run.check(
                        {"needs": {}, "most": 1, "platform": True},
                        at_limit,
                        after_change=after_change,
                        strict=True,
                    ),
                    [f"{allowed + 1} parts"],
                )


class PracticeRubricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wishes = json.loads((run.HERE / "wishes.json").read_text(encoding="utf-8"))

    def test_scheduled_invoice_workflow_matches_both_distinct_roles(self):
        case = self.wishes["files-gcp"]
        bucket, schedule, workflow, data = (
            "google_storage_bucket",
            "google_cloud_scheduler_job",
            "google_workflows_workflow",
            "google_bigquery_dataset",
        )
        self.assertEqual(run.check(case, linked_graph(bucket, schedule, workflow, data)), [])
        self.assertEqual(
            run.check(case, linked_graph(bucket, schedule, data)),
            ["no invoice processing or orchestration"],
        )
        self.assertEqual(
            run.check(case, linked_graph(bucket, workflow, data)),
            ["no background trigger or batch schedule"],
        )

    def test_forwarding_rule_can_be_explicitly_grouped_on_the_endpoint(self):
        case = self.wishes["hybrid-dns-aws"]
        endpoint, path, company = (
            "aws_route53_resolver_endpoint",
            "aws_vpn_connection",
            "archmorph_on_premises",
        )
        design = linked_graph(endpoint, path, company)
        endpoint_node, path_node, _ = design["nodes"]
        description = (
            "Associate a forwarding rule with application VPCs for the company.net suffix."
        )
        self.assertEqual(
            run.check(case, linked_graph(endpoint, path, company, "aws_route53_resolver_rule")), []
        )
        problem = ["no rule that forwards data centre names"]
        path_node["evidence"] = {"source": description}
        self.assertEqual(run.check(case, design), problem)
        for reason in (
            "Forwarding rules are available.",
            "The forwarding rule is not associated with the application VPCs.",
            "Do not associate a forwarding rule with the application VPCs.",
        ):
            with self.subTest(reason=reason):
                endpoint_node["evidence"] = {"source": reason}
                self.assertEqual(run.check(case, design), problem)
        endpoint_node["evidence"] = {"source": description}
        self.assertEqual(run.check(case, design), [])

    def test_backup_vault_evidence_must_apply_a_customer_managed_key_to_copies(self):
        case = self.wishes["backup-copy-aws"]
        design = linked_graph("aws_backup_plan", "aws_backup_vault")
        vault = design["nodes"][1]
        problem = ["no customer-managed encryption or re-encryption key"]
        for reason in (
            "Store copies encrypted with an AWS-managed KMS key.",
            "We do not encrypt the copies with a customer-managed KMS key.",
            "Encrypt copies with a customer-managed KMS key only if available.",
            "Encrypt source recovery points with a customer-managed KMS key.",
        ):
            with self.subTest(reason=reason):
                vault["evidence"] = {"source": reason}
                self.assertEqual(run.check(case, design), problem)
        vault["evidence"] = {
            "source": "Encrypt the copies with a customer-managed KMS key without granting production delete access."
        }
        self.assertEqual(run.check(case, design), [])
        self.assertEqual(run.check(case | {"embedded": {}}, design), problem)

    def test_release_role_evidence_can_be_on_any_responsible_node(self):
        case = self.wishes["release-platform-aws"]
        for kind, evidence in (
            (
                "aws_ecs_service",
                "Production services deploy the approved image through team-scoped cross-account roles.",
            ),
            (
                "aws_codepipeline",
                "Each pipeline assumes a role in another AWS account to deploy tested releases.",
            ),
            (
                "aws_codepipeline",
                "Assumes the action role in each target account from the tooling account to deploy.",
            ),
            (
                "aws_cloudformation_stack",
                "The target stacks are deployed via cross-account action roles.",
            ),
            (
                "aws_sfn_state_machine",
                "The workflow uses cross-account IAM roles for production deployments.",
            ),
            (
                "archmorph_external",
                "Uses a cross-account deployment role restricted to the protected workflow.",
            ),
        ):
            with self.subTest(kind=kind):
                design = linked_graph("aws_codepipeline", "aws_s3_bucket", kind)
                design["nodes"][2]["evidence"] = {"source": evidence}
                self.assertEqual(run.check(case, design), [])
                self.assertEqual(
                    run.check(case | {"embedded": {}}, design),
                    ["no cross-account deployment access"],
                )

    def test_release_role_evidence_requires_actual_cross_account_deployment_use(self):
        case = self.wishes["release-platform-aws"]
        design = linked_graph("aws_codepipeline", "aws_s3_bucket", "aws_cloudwatch_log_group")
        problem = ["no cross-account deployment access"]
        for evidence in (
            "Mentions cross-account deployment roles.",
            "Records when a pipeline deploys through cross-account roles.",
            "The deployment notes mention using a cross-account role.",
            "Deploys with a dedicated execution role in the destination account.",
            "Cross-account roles can read artifacts, but the pipeline deploys through a local role.",
            "Uses a cross-account role to audit deployments.",
            "Does not deploy through a cross-account role.",
        ):
            with self.subTest(evidence=evidence):
                design["nodes"][2]["evidence"] = {"source": evidence}
                self.assertEqual(run.check(case, design), problem)


BUSY = Response(503, headers={"Retry-After": "5"})


class RetryTests(unittest.TestCase):
    def test_a_bad_answer_of_the_model_is_a_failure_and_not_a_busy_model(self):
        client = Mock()
        client.post.return_value = Response(503)
        with patch.object(run.time, "sleep") as sleep:
            run.post_design(client, {}, "fixture")
        client.post.assert_called_once()
        sleep.assert_not_called()

    def test_an_unrelated_without_does_not_deny_what_follows(self):
        pattern = {"*": r"(?:deploy\w*).{0,60}cross-account roles?"}
        for reason, expected in (
            ("Deploys without rebuilding via cross-account roles.", True),
            ("Deploys without cross-account roles.", False),
            ("Never deploys via cross-account roles.", False),
            ("Deploys via cross-account roles when available.", False),
        ):
            with self.subTest(reason=reason):
                nodes = [{"kind": "aws_ecs_service", "evidence": {"source": reason}}]
                self.assertEqual(run.has_embedded_evidence(nodes, pattern), expected)

    def test_busy_can_recover_and_resends_the_same_body(self):
        client = Mock()
        client.post.side_effect = [Response(429), BUSY, Response(200)]
        body = {"text": "fixture"}
        with patch.object(run.time, "sleep") as sleep, redirect_stdout(io.StringIO()):
            result = run.post_design(client, body, "fixture")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(client.post.call_args_list, [call("/api/design", json=body)] * 3)
        self.assertEqual(sleep.call_args_list, [call(20)] * 2)

    def test_non_busy_http_errors_are_not_retried(self):
        client = Mock()
        client.post.return_value = Response(400)
        with patch.object(run.time, "sleep") as sleep:
            self.assertEqual(run.post_design(client, {}, "fixture").status_code, 400)
        client.post.assert_called_once()
        sleep.assert_not_called()

    def test_persistent_busy_excludes_steps_continues_and_fails_exit_status(self):
        client = Mock()
        client.post.side_effect = [BUSY] * 4 + [Response(200, json=graph("aws_s3_bucket"))]
        cases = {
            "fixture-1": {
                "text": "base",
                "needs": {},
                "changes": [{"change": "follow-up", "needs": {}}],
            },
            "fixture-2": {"text": "next", "needs": {}},
        }
        out = io.StringIO()
        with tempfile.TemporaryDirectory(dir=run.HERE) as tmp:
            here = Path(tmp)
            (here / "exam.json").write_text(json.dumps(cases), encoding="utf-8")
            save = here / "results.json"
            with (
                patch.object(run, "HERE", here),
                patch.object(run, "live_client", return_value=client),
                patch.object(run.time, "sleep") as sleep,
                patch.object(sys, "argv", ["run.py", "--exam", "--save", str(save)]),
                redirect_stdout(out),
            ):
                self.assertEqual(run.main(), 1)
            records = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(sleep.call_args_list, [call(20)] * 3)
        self.assertEqual(
            [entry["status"] for entry in records[:2]], ["not measured", "not measured"]
        )
        self.assertEqual([entry["problems"] for entry in records[:2]], [[], []])
        self.assertEqual([entry["strict_problems"] for entry in records[:2]], [[], []])
        self.assertEqual(records[1]["case"], "fixture-1: change-01")
        self.assertEqual(client.post.call_count, 5)
        self.assertIn("with the owner's rules: 1 passed, 0 failed, 2 not measured", out.getvalue())


class ReportTests(unittest.TestCase):
    def test_change_uses_the_examiner_override_and_platform_owner_limit(self):
        first = linked_graph(*(["aws_s3_bucket"] * 20))
        changed = linked_graph(*(["aws_s3_bucket"] * 21), "aws_lambda_function")
        case = {
            "text": "base",
            "needs": {},
            "platform": True,
            "most": 2,
            "changes": [
                {"change": "follow-up", "needs": {"compute": ["aws_lambda_function"]}, "most": 22}
            ],
        }
        client = Mock()
        client.post.side_effect = [Response(200, json=first), Response(200, json=changed)]
        out = io.StringIO()
        with patch.object(run, "live_client", return_value=client), redirect_stdout(out):
            rows = run.measure({"fixture": case}, [], exam=False)
            self.assertEqual(run.report(rows, aggregate=False), 0)
        self.assertEqual([row["problems"] for row in rows], [[], []])
        self.assertEqual([row["strict_problems"] for row in rows], [["20 parts"], []])
        self.assertIn(
            "with the examiner's stricter size limits: 1 passed, 1 failed, 0 not measured",
            out.getvalue(),
        )

    def test_both_scores_keep_missing_change_parts(self):
        design = linked_graph("aws_s3_bucket")
        case = {
            "text": "base",
            "needs": {},
            "changes": [{"change": "follow-up", "needs": {"compute": ["aws_lambda_function"]}}],
        }
        client = Mock()
        client.post.return_value = Response(200, json=design)
        with patch.object(run, "live_client", return_value=client), redirect_stdout(io.StringIO()):
            _, changed = run.measure({"fixture": case}, [], exam=True)
        expected = ["no new part for compute, only []"]
        self.assertEqual(changed["problems"], expected)
        self.assertEqual(changed["strict_problems"], expected)

    def test_aggregate_discloses_only_exact_totals_and_saves_private_details(self):
        cases = {
            "private-caseset-A": {
                "text": "private request",
                "needs": {"private component": ["aws_dynamodb_table"]},
                "avoid": ["aws_lambda_function"],
                "most": 2,
                "smallest": [],
                "check_by_hand": "private review notes",
            },
            "private-caseset-B": {"text": "request", "needs": {}},
            "private-caseset-C": {
                "text": "request",
                "needs": {},
                "changes": [{"change": "private follow-up", "needs": {}}],
            },
            "private-caseset-D": {"text": "request", "needs": {}, "most": 2, "smallest": []},
        }
        existing = ("archmorph_external", "archmorph_on_premises")
        fails = graph(
            *existing,
            "aws_lambda_function",
            "aws_s3_bucket",
            links=[(0, 2, "needs"), (2, 3, "needs")],
            questions=(),
        )
        replies = iter(
            [
                Response(200, json=fails),
                Response(400, text="private HTTP error"),
                *[BUSY] * 4,
                Response(200, json=linked_graph(*existing, "aws_s3_bucket")),
            ]
        )

        def post(*args, **kwargs):
            print("private stdout")
            print("private stderr", file=sys.stderr)
            logging.getLogger(__name__).warning("private log")
            return next(replies)

        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory(dir=run.HERE) as tmp:
            here = Path(tmp)
            (here / "exam.json").write_text(json.dumps(cases), encoding="utf-8")
            save = here / "results.json"
            with (
                patch.object(run, "HERE", here),
                patch.object(run, "live_client", return_value=Mock(post=post)),
                patch.object(run.time, "sleep"),
                patch.object(sys, "argv", ["run.py", "--exam", "--aggregate", "--save", str(save)]),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                self.assertEqual(run.main(), 1)
            rows = json.loads(save.read_text(encoding="utf-8"))
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "with the owner's rules: 1 passed, 2 failed, 2 not measured",
                "  missing part: 1, forbidden part: 1, too large: 0, not linked: 1, no questions: 1, other: 1",
                "with the examiner's stricter size limits: 0 passed, 3 failed, 2 not measured",
                "  missing part: 1, forbidden part: 1, too large: 2, not linked: 1, no questions: 1, other: 1",
            ],
        )
        self.assertEqual(rows[0]["by_hand"], "private review notes")
        self.assertEqual(rows[0]["design"], fails)
        self.assertEqual(rows[1]["strict_problems"], ["HTTP 400"])
        self.assertEqual(rows[4]["problems"], [])
        self.assertEqual(rows[4]["strict_problems"], ["3 parts"])

    def test_aggregate_rejects_named_selection_without_echoing_the_name(self):
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(sys, "argv", ["run.py", "--exam", "--aggregate", "private-selection"]),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as caught,
        ):
            run.main()
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private-selection", err.getvalue())

    def test_aggregate_hides_unexpected_app_error_details(self):
        out, err = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory(dir=run.HERE) as tmp:
            here = Path(tmp)
            (here / "exam.json").write_text(
                '{"fixture": {"text": "fixture", "needs": {}}}', encoding="utf-8"
            )
            with (
                patch.object(run, "HERE", here),
                patch.object(
                    run, "live_client", side_effect=RuntimeError("private application details")
                ),
                patch.object(sys, "argv", ["run.py", "--exam", "--aggregate"]),
                redirect_stdout(out),
                redirect_stderr(err),
            ):
                self.assertEqual(run.main(), 1)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "Aggregate run could not complete.\n")
