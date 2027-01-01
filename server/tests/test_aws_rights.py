import pytest

from archmorph.capture import CaptureError, capture_terraform_with_warnings
from archmorph.compare import compare_graphs
from archmorph.graph import Connection, Graph
from archmorph.promises import OnlyWithApproval, check_promises
from archmorph.ship import ship_graph

PARTS = """
resource "aws_s3_bucket" "docs" {}
resource "aws_s3_bucket" "logs" {}
resource "aws_sqs_queue" "jobs" {}
resource "aws_dynamodb_table" "orders" {}
resource "aws_iam_role" "agent" {}
resource "aws_lambda_function" "agent" {
  role = aws_iam_role.agent.arn
}
"""


def _capture(policy: str, extra: str = "") -> tuple[Graph, list[str]]:
    return capture_terraform_with_warnings({"main.tf": PARTS + extra, "iam.tf": policy})


def _links(graph: Graph, source: str = "aws_lambda_function.agent") -> dict[str, Connection]:
    return {link.target: link for link in graph.connections if link.source == source}


def _rights(link: Connection) -> list[str] | None:
    return None if link.rights is None else [right.name for right in link.rights]


def test_inline_policy_gives_rights_with_evidence() -> None:
    graph, _ = _capture(
        """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.docs.arn}/*" },
      { Effect = "Allow", Action = "sqs:SendMessage", Resource = aws_sqs_queue.jobs.arn },
    ]
  })
}
"""
    )
    links = _links(graph)
    assert _rights(links["aws_s3_bucket.docs"]) == ["read"]
    assert links["aws_s3_bucket.docs"].rights[0].evidence.source == "iam.tf:5"  # type: ignore[index]
    assert links["aws_s3_bucket.docs"].kind == "needs"
    assert _rights(links["aws_sqs_queue.jobs"]) == ["send"]
    assert "aws_s3_bucket.logs" not in links
    assert "aws_dynamodb_table.orders" not in links


def test_policy_document_and_attachment() -> None:
    graph, warnings = _capture(
        """data "aws_iam_policy_document" "d" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.orders.arn]
  }
}
resource "aws_iam_policy" "p" {
  policy = data.aws_iam_policy_document.d.json
}
resource "aws_iam_role_policy_attachment" "a" {
  role       = aws_iam_role.agent.name
  policy_arn = aws_iam_policy.p.arn
}
"""
    )
    link = _links(graph)["aws_dynamodb_table.orders"]
    assert _rights(link) == ["read", "write"]
    assert link.rights[0].evidence.source == "iam.tf:2"  # type: ignore[index]
    assert not any("data block" in warning for warning in warnings)


def test_agentcore_runtime_and_existing_link_not_doubled() -> None:
    graph, _ = capture_terraform_with_warnings(
        {
            "main.tf": """
resource "aws_s3_bucket" "docs" {}
resource "aws_iam_role" "r" {}
resource "aws_bedrockagentcore_agent_runtime" "a" {
  role_arn = aws_iam_role.r.arn
  environment_variables = { BUCKET = aws_s3_bucket.docs.id }
}
resource "aws_iam_role_policy" "p" {
  role   = aws_iam_role.r.id
  policy = <<EOF
{"Statement": [{"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "*"}]}
EOF
}
"""
        }
    )
    links = [
        link
        for link in graph.connections
        if (link.source, link.target)
        == ("aws_bedrockagentcore_agent_runtime.a", "aws_s3_bucket.docs")
    ]
    assert len(links) == 1
    assert _rights(links[0]) == ["read"]


def test_star_gives_every_part_of_the_service_and_says_so() -> None:
    graph, warnings = _capture(
        """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "s3:*", Resource = "*" }] })
}
"""
    )
    links = _links(graph)
    assert _rights(links["aws_s3_bucket.docs"]) == ["read", "write"]
    assert _rights(links["aws_s3_bucket.logs"]) == ["read", "write"]
    assert "aws_sqs_queue.jobs" not in links
    said = "* gives aws_lambda_function.agent rights to every part of s3"
    assert any(said in warning for warning in warnings)


@pytest.mark.parametrize(
    "statement",
    [
        'Effect = "Allow", Action = var.actions, Resource = aws_s3_bucket.docs.arn',
        'Effect = "Allow", Action = "s3:GetObject", Resource = var.bucket',
        'Effect = "Allow", Action = "s3:GetObject", Resource = aws_s3_bucket.docs.arn, '
        'Condition = { Bool = { "aws:SecureTransport" = "true" } }',
        'Effect = "Allow", NotAction = "s3:DeleteObject", Resource = aws_s3_bucket.docs.arn',
        'Effect = "Allow", Action = "s3:GetObject", NotResource = aws_s3_bucket.logs.arn',
        'Effect = "Deny", Action = "s3:GetObject", Resource = aws_s3_bucket.docs.arn',
        'Effect = "Allow", Action = "s3:PutBucketPolicy", Resource = aws_s3_bucket.docs.arn',
    ],
)
def test_what_cannot_be_decided_is_unknown_and_warned(statement: str) -> None:
    graph, warnings = _capture(
        f"""resource "aws_iam_role_policy" "p" {{
  role = aws_iam_role.agent.id
  policy = jsonencode({{ Statement = [{{ {statement} }}] }})
}}
"""
    )
    link = _links(graph)["aws_s3_bucket.docs"]
    assert link.kind == "unknown"
    assert link.rights is None
    assert any("cannot tell what aws_lambda_function.agent may do" in w for w in warnings)


@pytest.mark.parametrize(
    "policy",
    [
        """resource "aws_iam_role_policy_attachment" "a" {
  role       = aws_iam_role.agent.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonS3FullAccess"
}
""",
        """resource "aws_iam_role_policy_attachment" "a" {
  role       = aws_iam_role.agent.name
  policy_arn = var.policy
}
""",
        """resource "aws_iam_role_policy" "p" {
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.gone.json
}
""",
    ],
)
def test_managed_or_missing_policy_is_unknown(policy: str) -> None:
    graph, warnings = _capture(policy)
    links = _links(graph)
    for target in ("aws_s3_bucket.docs", "aws_sqs_queue.jobs", "aws_dynamodb_table.orders"):
        assert links[target].kind == "unknown"
    assert warnings


def test_permissions_boundary_makes_rights_unknown() -> None:
    graph, _ = capture_terraform_with_warnings(
        {
            "main.tf": PARTS.replace(
                'resource "aws_iam_role" "agent" {}',
                'resource "aws_iam_role" "agent" {\n  permissions_boundary = var.boundary\n}',
            )
            + """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "s3:GetObject",
    Resource = "*" }] })
}
"""
        }
    )
    assert _links(graph)["aws_s3_bucket.docs"].rights is None
    assert _links(graph)["aws_s3_bucket.docs"].kind == "unknown"


def test_read_only_link_keeps_only_with_approval() -> None:
    policy = """resource "aws_iam_role_policy" "p" {{
  role = aws_iam_role.agent.id
  policy = jsonencode({{ Statement = [{{ Effect = "Allow", Action = "{action}",
    Resource = aws_s3_bucket.docs.arn }}] }})
}}
"""
    promise = OnlyWithApproval(
        id="p",
        kind="only_with_approval",
        sources=["aws_lambda_function.agent"],
        targets=["aws_s3_bucket.docs"],
    )
    read, _ = _capture(policy.format(action="s3:GetObject"))
    write, _ = _capture(policy.format(action="s3:PutObject"))
    assert check_promises(read, [promise]).answers[0].answer == "holds"
    assert check_promises(write, [promise]).answers[0].answer == "broken"
    unknown = read.model_copy(
        update={
            "connections": [link.model_copy(update={"rights": None}) for link in read.connections]
        }
    )
    assert check_promises(unknown, [promise]).answers[0].answer == "broken"


def test_rights_are_saved_compared_and_exported() -> None:
    graph, _ = _capture(
        """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "s3:GetObject",
    Resource = aws_s3_bucket.docs.arn }] })
}
"""
    )
    saved = Graph.model_validate_json(graph.model_dump_json())
    assert saved == graph
    link = _links(saved)["aws_s3_bucket.docs"]
    plain = saved.model_copy(
        update={
            "connections": [
                item.model_copy(update={"rights": None}) if item.id == link.id else item
                for item in saved.connections
            ]
        }
    )
    assert "rights" not in plain.model_dump_json()
    change = compare_graphs(plain, saved).connections.changed
    assert [item.id for item in change] == [link.id]
    assert set(change[0].fields) == {"rights"}
    files = ship_graph(saved).files
    assert '#   may read, from "iam.tf:3"' in files["main.tf"]


def test_rights_validation() -> None:
    evidence = {"source": "x", "status": "stated"}
    base = {"id": "l", "source": "a", "target": "b", "evidence": evidence}
    with pytest.raises(ValueError):
        Connection.model_validate({**base, "rights": []})
    with pytest.raises(ValueError):
        Connection.model_validate({**base, "rights": [{"name": "read", "evidence": evidence}] * 2})
    with pytest.raises(ValueError):
        Connection.model_validate({**base, "rights": [{"name": "admin", "evidence": evidence}]})


@pytest.mark.parametrize(
    "policy",
    [
        'data "aws_iam_policy_document" "d" {}\ndata "aws_iam_policy_document" "d" {}\n',
        'resource "aws_iam_role_policy" "p" {\n  role = aws_iam_role.agent.id\n'
        '  policy = "{not json"\n}\n',
        'resource "aws_iam_role_policy" "p" {\n  role = aws_iam_role.agent.id\n'
        '  policy = jsonencode({ Statement = "x" })\n}\n',
        'resource "aws_iam_role_policy" "p" {\n  role = aws_iam_role.agent.id\n'
        "  policy = jsonencode([1, 2])\n}\n",
        'resource "aws_iam_role_policy" "p" {\n  role = aws_iam_role.agent.id\n'
        '  policy = "[{\\"Statement\\": 1}]"\n}\n',
    ],
)
def test_hostile_policies_fail_safely(policy: str) -> None:
    try:
        graph, _ = _capture(policy)
    except CaptureError:
        return
    assert all(link.rights is None for link in graph.connections)


def test_role_missing_from_files_is_unknown_and_variable_role_stays_as_before() -> None:
    parts = 'resource "aws_s3_bucket" "docs" {}\n'
    missing = 'resource "aws_lambda_function" "a" {\n  role = aws_iam_role.gone.arn\n}\n'
    graph, warnings = capture_terraform_with_warnings({"main.tf": parts + missing})
    assert [w.split(": ")[0] for w in warnings] == ["main.tf:3"]
    assert "aws_iam_role.gone is not in the files" in warnings[0]
    [link] = graph.connections
    assert (link.target, link.kind, link.rights) == ("aws_s3_bucket.docs", "unknown", None)

    variable = 'resource "aws_lambda_function" "a" {\n  role = var.role_arn\n}\n'
    graph, warnings = capture_terraform_with_warnings({"main.tf": parts + variable})
    assert warnings == []
    assert graph.connections == []


def _unknown(policy: str, extra: str = "") -> tuple[dict[str, Connection], list[str]]:
    graph, warnings = _capture(policy, extra)
    return _links(graph), warnings


@pytest.mark.parametrize(
    "resource",
    [
        'replace(aws_s3_bucket.docs.arn, "docs", "logs")',
        '"${aws_s3_bucket.docs.arn}-copy"',
        '"prefix-${aws_s3_bucket.docs.arn}"',
        "aws_s3_bucket.docs.id",
    ],
)
def test_transformed_resource_is_not_known(resource: str) -> None:
    links, warnings = _unknown(
        f"""resource "aws_iam_role_policy" "p" {{
  role = aws_iam_role.agent.id
  policy = jsonencode({{
    Statement = [{{ Effect = "Allow", Action = "s3:GetObject", Resource = {resource} }}]
  }})
}}
"""
    )
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert links["aws_s3_bucket.logs"].kind == "unknown"
    assert any("a resource is not known" in warning for warning in warnings)


@pytest.mark.parametrize(
    "role",
    ['var.flag ? aws_iam_role.agent.id : "other"', '"agent"', "var.role"],
)
def test_policy_with_an_unresolved_role_is_unknown(role: str) -> None:
    links, warnings = _unknown(
        f"""resource "aws_iam_role_policy" "p" {{
  role = {role}
  policy = jsonencode({{
    Statement = [{{ Effect = "Allow", Action = "s3:GetObject", Resource = aws_s3_bucket.docs.arn }}]
  }})
}}
"""
    )
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert links["aws_s3_bucket.docs"].rights is None
    assert any("the role of aws_iam_role_policy.p is not known" in w for w in warnings)


def test_statement_without_effect_is_unknown() -> None:
    links, warnings = _unknown(
        """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({
    Statement = [{ Action = "s3:GetObject", Resource = aws_s3_bucket.docs.arn }]
  })
}
"""
    )
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert any("its effect is not known" in warning for warning in warnings)


def test_dynamic_inline_policy_is_unknown() -> None:
    graph, warnings = capture_terraform_with_warnings(
        {
            "main.tf": PARTS.replace(
                'resource "aws_iam_role" "agent" {}',
                """resource "aws_iam_role" "agent" {
  dynamic "inline_policy" {
    for_each = var.policies
    content {
      name   = inline_policy.key
      policy = inline_policy.value
    }
  }
}""",
            )
        }
    )
    links = _links(graph)
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert any("a dynamic inline_policy" in warning for warning in warnings)


def test_deeply_nested_json_policy_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    # Python's decoder raises RecursionError, not ValueError, when JSON nests too deeply.
    def too_deep(text: str) -> object:
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr("archmorph.aws_rights.json.loads", too_deep)
    links, warnings = _unknown(
        """resource "aws_iam_role_policy" "p" {
  role   = aws_iam_role.agent.id
  policy = "[[[[]]]]"
}
"""
    )
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert any("not plain JSON" in warning for warning in warnings)


def test_rights_may_not_give_more_links_than_a_design_holds() -> None:
    agents = "".join(
        f'resource "aws_lambda_function" "a{i}" {{\n  role = aws_iam_role.agent.arn\n}}\n'
        for i in range(60)
    )
    buckets = "".join(f'resource "aws_s3_bucket" "b{i}" {{}}\n' for i in range(100))
    with pytest.raises(CaptureError, match="at most"):
        _capture(
            """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "s3:*", Resource = "*" }] })
}
""",
            agents + buckets,
        )


def test_override_json_of_a_document_is_unknown() -> None:
    links, warnings = _unknown(
        """data "aws_iam_policy_document" "d" {
  override_json = var.extra
  statement {
    actions   = ["s3:GetObject"]
    resources = [aws_s3_bucket.docs.arn]
  }
}
resource "aws_iam_role_policy" "p" {
  role   = aws_iam_role.agent.id
  policy = data.aws_iam_policy_document.d.json
}
"""
    )
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert any("override_json is not read" in warning for warning in warnings)


def test_inline_policy_written_as_an_argument_is_unknown() -> None:
    graph, warnings = capture_terraform_with_warnings(
        {
            "main.tf": PARTS.replace(
                'resource "aws_iam_role" "agent" {}',
                """resource "aws_iam_role" "agent" {
  inline_policy = [{ name = "p", policy = var.policy }]
}""",
            )
        }
    )
    links = _links(graph)
    assert links["aws_s3_bucket.docs"].kind == "unknown"
    assert any("an inline_policy written as an argument" in warning for warning in warnings)


def test_attachment_to_users_only_leaves_the_role_as_it_is() -> None:
    links, warnings = _unknown(
        """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({
    Statement = [{ Effect = "Allow", Action = "s3:GetObject", Resource = aws_s3_bucket.docs.arn }]
  })
}
resource "aws_iam_policy" "x" {
  policy = jsonencode({ Statement = [{ Effect = "Allow", Action = "*", Resource = "*" }] })
}
resource "aws_iam_policy_attachment" "users" {
  name       = "users"
  users      = ["someone"]
  policy_arn = aws_iam_policy.x.arn
}
"""
    )
    assert _rights(links["aws_s3_bucket.docs"]) == ["read"]
    assert "aws_sqs_queue.jobs" not in links
    assert not any("aws_iam_policy_attachment.users" in warning for warning in warnings)


def test_link_budget_counts_the_links_that_were_read(monkeypatch: pytest.MonkeyPatch) -> None:
    policy = """resource "aws_iam_role_policy" "p" {
  role = aws_iam_role.agent.id
  policy = jsonencode({
    Statement = [{ Effect = "Allow", Action = "s3:GetObject", Resource = "*" }]
  })
}
"""
    graph, _ = _capture(policy)
    monkeypatch.setattr("archmorph.aws_rights.MAX_CONNECTIONS", len(graph.connections))
    _capture(policy)
    # The design is full, so one more link that was read leaves no room for the rights.
    extra = 'resource "aws_sqs_queue" "more" {\n  policy = aws_sqs_queue.jobs.arn\n}\n'
    with pytest.raises(CaptureError, match="at most"):
        _capture(policy, extra)
