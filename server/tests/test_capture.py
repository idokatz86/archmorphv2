import re
import time
from operator import index
from pathlib import Path
from typing import SupportsIndex

import pytest
from fastapi.testclient import TestClient
from hcl2.api import parses

from archmorph import capture
from archmorph.app import create_app
from archmorph.capture import (
    CaptureError,
    _check_heredocs,
    _scan_template_text,
    capture_terraform,
    capture_terraform_with_warnings,
)


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    return TestClient(create_app(tmp_path / "missing"))


def test_three_clouds_and_cycles(client: TestClient) -> None:
    files = {
        "aws/main.tf": """provider "aws" {
  region = "us-east-1"
}
resource "aws_lambda_function" "api" {
  role = aws_iam_role.api.arn
  again = "${aws_iam_role.api.name}"
  depends_on = [aws_iam_role.api]
}
resource "aws_iam_role" "api" {
  foo = aws_lambda_function.api.id
}
""",
        "azure.tf": """resource "azurerm_resource_group" "rg" {
  location = "westeurope"
}
resource "azapi_resource" "example" {
  parent_id = azurerm_resource_group.rg.id
}
""",
        "google.tf": """provider "google" {
  region = "europe-west1"
}
resource "google_storage_bucket" "bucket" {}
resource "unknown_service" "other" {}
""",
    }
    response = client.post("/api/capture/terraform", json={"files": files})
    assert response.status_code == 200
    result = response.json()
    nodes = {node["id"]: node for node in result["nodes"]}
    assert nodes["aws_lambda_function.api"] == {
        "id": "aws_lambda_function.api",
        "name": "api",
        "kind": "aws_lambda_function",
        "provider": "aws",
        "region": "us-east-1",
        "zones": [],
        "evidence": {"source": "aws/main.tf:4", "status": "observed"},
    }
    assert nodes["azurerm_resource_group.rg"]["region"] == "westeurope"
    assert nodes["azapi_resource.example"]["provider"] == "azure"
    assert nodes["google_storage_bucket.bucket"]["region"] == "europe-west1"
    assert nodes["google_storage_bucket.bucket"]["provider"] == "gcp"
    assert nodes["unknown_service.other"]["provider"] == "other"
    edges = {(edge["source"], edge["target"]): edge for edge in result["connections"]}
    assert len(edges) == 3
    assert edges[("aws_lambda_function.api", "aws_iam_role.api")]["evidence"] == {
        "source": "aws/main.tf:5",
        "status": "observed",
    }
    assert ("aws_iam_role.api", "aws_lambda_function.api") in edges
    assert result["warnings"] == []
    assert capture_terraform(files).model_dump() == {
        "nodes": result["nodes"],
        "connections": result["connections"],
    }
    reversed_files = dict(reversed(list(files.items())))
    assert client.post("/api/capture/terraform", json={"files": reversed_files}).json() == result


def test_warnings_and_excluded_references(client: TestClient) -> None:
    text = """module "x" {
  source = "./module"
}
data "aws_a" "x" {}
resource "aws_a" "x" {
  count = 2
  for_each = var.items
  a = var.aws_a.x
  b = local.aws_a.x
  c = data.aws_a.x.id
  d = module.x.aws_a.x
}
"""
    result = client.post("/api/capture/terraform", json={"files": {"main.tf": text}}).json()
    assert len(result["nodes"]) == 1
    assert result["connections"] == []
    assert result["warnings"] == [
        "main.tf:1: module block was not expanded",
        "main.tf:4: data block was not expanded",
        "main.tf:6: count was not expanded",
        "main.tf:7: for_each was not expanded",
        "main.tf:9: local.aws_a is not defined",
    ]


def test_regions_and_provider_aliases(client: TestClient) -> None:
    text = """provider "aws" {
  region = "default"
}
provider "aws" {
  alias = "west"
  region = "west"
}
resource "aws_a" "aliased" {
  provider = aws.west
}
resource "aws_a" "dynamic" {
  region = var.region
}
resource "aws_a" "explicit" {
  region = "specific"
}
resource "aws_a" "default" {
  provider = aws
}
"""
    result = client.post("/api/capture/terraform", json={"files": {"main.tf": text}}).json()
    nodes = {node["name"]: node for node in result["nodes"]}
    assert nodes["aliased"]["region"] == "west"
    assert nodes["dynamic"]["region"] is None
    assert nodes["explicit"]["region"] == "specific"
    assert nodes["default"]["region"] == "default"
    assert result["connections"] == []


def test_literal_zones_and_nonliteral_warnings(client: TestClient) -> None:
    files = {
        "aws.tf": """resource "aws_instance" "aws" {
  availability_zone = "eu-west-1a"
  availability_zones = ["eu-west-1b", "eu-west-1c"]
  zones = var.zones
}
""",
        "gcp.tf": """resource "google_compute_instance" "gcp" {
  zone = "europe-west1-b"
  zones = ["europe-west1-c", var.zone]
}
""",
        "azure.tf": """resource "azurerm_linux_virtual_machine" "azure" {
  availability_zone = 1
  zone = var.zone
  location = "westeurope"
}
""",
    }
    result = client.post("/api/capture/terraform", json={"files": files}).json()
    nodes = {node["id"]: node for node in result["nodes"]}

    assert nodes["aws_instance.aws"]["zones"] == ["eu-west-1a", "eu-west-1b", "eu-west-1c"]
    assert nodes["aws_instance.aws"]["region"] is None
    assert nodes["google_compute_instance.gcp"]["zones"] == []
    assert nodes["google_compute_instance.gcp"]["region"] is None
    assert nodes["azurerm_linux_virtual_machine.azure"]["zones"] == ["1"]
    assert nodes["azurerm_linux_virtual_machine.azure"]["region"] == "westeurope"
    assert result["warnings"] == [
        "aws.tf:4: zones was not expanded",
        "azure.tf:3: zone was not expanded",
        "gcp.tf:3: zones was not expanded",
    ]


def test_partial_zone_list_is_unknown_in_failure_analysis(client: TestClient) -> None:
    response = client.post(
        "/api/capture/terraform",
        json={
            "files": {
                "main.tf": """resource "aws_instance" "partial" {
  availability_zone = "eu-west-1b"
  availability_zones = ["eu-west-1a", var.other]
  zones = ["eu-west-1c"]
}
resource "aws_instance" "known" {
  zone = "eu-west-1a"
}
"""
            }
        },
    )
    assert response.status_code == 200
    result = response.json()
    nodes = {node["name"]: node for node in result["nodes"]}
    assert nodes["partial"]["zones"] == []
    assert result["warnings"] == ["main.tf:3: availability_zones was not expanded"]
    failure = client.post(
        "/api/stress/failure",
        json={
            "graph": {"nodes": result["nodes"], "connections": result["connections"]},
            "failure": {"type": "zone", "value": "eu-west-1a"},
        },
    )
    assert failure.status_code == 200
    assert failure.json()["unknown"] == ["aws_instance.partial"]
    assert [item["node_id"] for item in failure.json()["affected"]] == ["aws_instance.known"]


@pytest.mark.parametrize("zone", ['zone = ""', 'zones = ["  "]', 'zones = ["eu-west-1a", "  "]'])
def test_blank_zone_is_omitted_with_warning(client: TestClient, zone: str) -> None:
    response = client.post(
        "/api/capture/terraform",
        json={"files": {"main.tf": f'resource "aws_instance" "test" {{\n  {zone}\n}}\n'}},
    )
    assert response.status_code == 200
    result = response.json()
    assert result["nodes"][0]["zones"] == (["eu-west-1a"] if "eu-west-1a" in zone else [])
    assert result["warnings"] == [f"main.tf:2: {zone.split(' = ')[0]} was not expanded"]


@pytest.mark.parametrize("with_comments", [False, True])
def test_multiline_literal_zone_list(client: TestClient, with_comments: bool) -> None:
    comment = "  # first zone\n" if with_comments else ""
    inline_comment = " # second zone" if with_comments else ""
    response = client.post(
        "/api/capture/terraform",
        json={
            "files": {
                "main.tf": 'resource "aws_instance" "test" {\n'
                f"  availability_zones = [\n{comment}"
                '    "eu-west-1a",\n'
                f'    "eu-west-1b",{inline_comment}\n'
                "  ]\n}\n"
            }
        },
    )
    assert response.status_code == 200
    assert response.json()["nodes"][0]["zones"] == ["eu-west-1a", "eu-west-1b"]
    assert response.json()["warnings"] == []


def test_captured_zone_failure_and_azure_zone_scope(client: TestClient) -> None:
    captured = client.post(
        "/api/capture/terraform",
        json={
            "files": {
                "main.tf": """resource "google_compute_instance" "lost" {
  zone = "europe-west1-b"
}
resource "google_compute_instance" "safe" {
  zone = "europe-west1-c"
}
"""
            }
        },
    )
    assert captured.status_code == 200
    failed = client.post(
        "/api/stress/failure",
        json={
            "graph": {
                "nodes": captured.json()["nodes"],
                "connections": captured.json()["connections"],
            },
            "failure": {"type": "zone", "value": "europe-west1-b"},
        },
    )
    assert failed.status_code == 200
    assert [item["node_id"] for item in failed.json()["affected"]] == [
        "google_compute_instance.lost"
    ]

    azure = client.post(
        "/api/capture/terraform",
        json={
            "files": {
                "main.tf": """resource "azurerm_linux_virtual_machine" "east" {
  location = "eastus"
  zone = 1
}
resource "azurerm_linux_virtual_machine" "west" {
  location = "westus"
  zone = 1
}
"""
            }
        },
    )
    ambiguous = client.post(
        "/api/stress/failure",
        json={
            "graph": {"nodes": azure.json()["nodes"], "connections": []},
            "failure": {"type": "zone", "value": "1"},
        },
    )
    assert ambiguous.status_code == 422
    assert ambiguous.json()["detail"] == (
        "Azure zone failures require a region; zone-only requests are ambiguous"
    )


def test_plain_text_region_encodings(client: TestClient) -> None:
    text = r"""resource "aws_a" "unicode" {
  region = "a\U0001F600"
}
resource "aws_a" "escaped" {
  region = "$${literal}"
}
resource "aws_a" "template" {
  region = "%{ if var.x }west%{ endif }"
}
resource "aws_a" "heredoc" {
  region = <<-EOT
    west
  EOT
}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    nodes = {node["name"]: node for node in response.json()["nodes"]}
    assert nodes["unicode"]["region"] == "a😀"
    assert nodes["escaped"]["region"] == "${literal}"
    assert nodes["template"]["region"] is None
    assert nodes["heredoc"]["region"] == "west\n"


def test_invalid_resource_identifiers_are_rejected(client: TestClient) -> None:
    text = r'resource "aws_a" "bad\nname" {}'
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:1" in response.json()["detail"]


def test_unquoted_block_labels(client: TestClient) -> None:
    text = 'provider aws {\n  region = "west"\n}\nresource aws_a example {}\n'
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    assert response.json()["nodes"][0]["id"] == "aws_a.example"
    assert response.json()["nodes"][0]["region"] == "west"


def test_templates_indexes_and_reference_lines(client: TestClient) -> None:
    text = """resource "aws_a" "source" {
  script = <<-SCRIPT
    hello ${aws_b.target[0].id}
    $${aws_c.escaped.id}
  SCRIPT
  description = "%{ if aws_d.conditional.id }yes%{ endif }"
  late = aws_b.target.id
}
resource "aws_b" "target" {}
resource "aws_c" "escaped" {}
resource "aws_d" "conditional" {}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    edges = {edge["target"]: edge for edge in response.json()["connections"]}
    assert set(edges) == {"aws_b.target", "aws_d.conditional"}
    assert edges["aws_b.target"]["evidence"]["source"] == "main.tf:3"
    assert edges["aws_d.conditional"]["evidence"]["source"] == "main.tf:6"


def test_template_comments_and_heredoc_reference_lines(client: TestClient) -> None:
    text = """resource "aws_a" "source" {
  script = <<EOF
${join("", [ /* } */ aws_b.target.id])}
EOF
}
resource "aws_c" "multiline" {
  script = <<EOF
${
  aws_b.target.id
}
EOF
}
resource "aws_b" "target" {}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    edges = {edge["source"]: edge for edge in response.json()["connections"]}
    assert edges["aws_a.source"]["evidence"]["source"] == "main.tf:3"
    assert edges["aws_c.multiline"]["evidence"]["source"] == "main.tf:9"


def test_crlf_terraform_preserves_evidence_lines(client: TestClient) -> None:
    text = (
        'resource "aws_a" "source" {\n'
        "  script = <<EOF\n"
        "${aws_b.target.id}\n"
        "EOF\n"
        "}\n"
        'resource "aws_b" "target" {}\n'
    )
    expected = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    response = client.post(
        "/api/capture/terraform", json={"files": {"main.tf": text.replace("\n", "\r\n")}}
    )
    assert expected.status_code == response.status_code == 200
    assert response.json() == expected.json()
    assert response.json()["connections"][0]["evidence"]["source"] == "main.tf:3"


def test_template_line_counting_is_incremental() -> None:
    class CountingText(str):
        scanned = 0

        def count(
            self, sub: str, start: SupportsIndex | None = None, end: SupportsIndex | None = None
        ) -> int:
            start_index = 0 if start is None else index(start)
            end_index = len(self) if end is None else index(end)
            self.scanned += end_index - start_index
            return super().count(sub, start, end)

    text = CountingText("$${escaped}\n${\naws_b.target.id}\n" + "${aws_b.target.id}\n" * 100)
    references = _scan_template_text(text, "main.tf", 3, [], True)
    assert references == [("aws_b.target", line) for line in range(5, 106)]
    assert text.scanned <= len(text)


def test_nested_template_reference_line(client: TestClient) -> None:
    text = """resource "aws_a" "source" {
  script = <<EOF
${"%{ if aws_b.target.id }yes%{ endif }"}
EOF
}
resource "aws_b" "target" {}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    assert response.json()["connections"][0]["evidence"]["source"] == "main.tf:3"
    invalid = text.replace("%{ if aws_b.target.id }yes%{ endif }", "%{ endif }")
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": invalid}})
    assert response.status_code == 422
    assert "main.tf:3" in response.json()["detail"]


@pytest.mark.parametrize("alias", ["", 'alias = "west"'])
def test_duplicate_provider_configuration(client: TestClient, alias: str) -> None:
    files = {
        "a.tf": f'provider "aws" {{\n{alias}\n}}',
        "b.tf": f'provider "aws" {{\n{alias}\n}}',
    }
    response = client.post("/api/capture/terraform", json={"files": files})
    assert response.status_code == 422
    assert "b.tf:1" in response.json()["detail"]
    assert "Duplicate provider" in response.json()["detail"]


def test_deep_traversal_returns_capture_error(client: TestClient) -> None:
    text = 'resource "aws_a" "x" {\n  value = aws_b.target' + ".x" * 800 + "\n}\n"
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:1: Terraform nesting is too deep" in response.json()["detail"]
    with pytest.raises(CaptureError, match="Terraform nesting is too deep"):
        capture_terraform({"main.tf": text})


def test_loop_variables_are_not_resource_dependencies(client: TestClient) -> None:
    text = """resource "aws_a" "source" {}
resource "aws_b" "target" {}
resource "aws_c" "expression" {
  values = [for aws_b in [aws_a.source] : aws_b.target]
}
resource "aws_c" "template" {
  script = "%{ for aws_b in [aws_a.source] }${aws_b.target.id}%{ endfor }"
}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    edges = {(edge["source"], edge["target"]) for edge in response.json()["connections"]}
    assert edges == {
        ("aws_c.expression", "aws_a.source"),
        ("aws_c.template", "aws_a.source"),
    }


def test_dynamic_block_iterator_is_not_a_resource_dependency(client: TestClient) -> None:
    text = """resource "aws_a" "input" {}
resource "aws_vpc" "value" {}
resource "aws_c" "explicit" {
  dynamic "setting" {
    for_each = aws_a.input.items
    iterator = aws_vpc
    labels = [aws_vpc.value.name]
    content {
      id = aws_vpc.value.id
    }
  }
}
resource "aws_c" "default" {
  dynamic "aws_vpc" {
    for_each = aws_a.input.items
    labels = [aws_vpc.value.name]
    content {
      id = aws_vpc.value.id
    }
  }
}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    edges = {(edge["source"], edge["target"]) for edge in response.json()["connections"]}
    assert edges == {
        ("aws_c.default", "aws_a.input"),
        ("aws_c.explicit", "aws_a.input"),
    }


def test_template_expression_requires_one_expression(client: TestClient) -> None:
    text = """resource "aws_a" "source" {
  script = <<EOF
${true
other = aws_b.target.id}
EOF
}
resource "aws_b" "target" {}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:3: Invalid Terraform template expression" in response.json()["detail"]


def test_template_for_directive_binds_outer_iterator(client: TestClient) -> None:
    text = """resource "aws_a" "source" {}
resource "aws_b" "target" {}
resource "aws_c" "result" {
  value = "%{ for aws_b in [for item in [aws_a.source] : item] }${aws_b.target.id}%{ endfor }"
}
"""
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 200
    edges = {(edge["source"], edge["target"]) for edge in response.json()["connections"]}
    assert edges == {("aws_c.result", "aws_a.source")}


@pytest.mark.parametrize(
    "text",
    [
        'output "x" { value = "%{ endif }" }',
        'data "aws_a" "x" { value = "%{ endfor }" }',
        'module "x" { value = "%{ if true }unfinished" }',
        'output "x" { value = <<EOF\n${aws_b.}\nEOF\n}',
    ],
)
def test_templates_are_validated_in_all_blocks(client: TestClient, text: str) -> None:
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:" in response.json()["detail"]


def test_invalid_heredoc_expression_is_rejected(client: TestClient) -> None:
    text = 'resource "aws_a" "x" {\n  value = <<EOF\n${aws_b.}\nEOF\n}\n'
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:3" in response.json()["detail"]


@pytest.mark.parametrize(
    "filename",
    [
        "../main.tf",
        "/main.tf",
        "a/../main.tf",
        "a//main.tf",
        "a\\main.tf",
        "x.tf.json",
        "x\n.tf",
        "C:/main.tf",
    ],
)
def test_bad_filenames(client: TestClient, filename: str) -> None:
    assert client.post("/api/capture/terraform", json={"files": {filename: ""}}).status_code == 422


def test_file_limits(client: TestClient) -> None:
    for count, status in [(50, 200), (51, 422)]:
        files = {f"{i}.tf": "" for i in range(count)}
        assert client.post("/api/capture/terraform", json={"files": files}).status_code == status
    for text, status in [(" " * 1_000_000, 200), (" " * 1_000_001, 422), ("é" * 500_001, 422)]:
        response = client.post("/api/capture/terraform", json={"files": {"a.tf": text}})
        assert response.status_code == status


def test_invalid_input_never_returns_a_partial_graph(client: TestClient) -> None:
    response = client.post(
        "/api/capture/terraform",
        json={
            "files": {"a.tf": 'resource "aws_a" "x" {}', "bad.tf": 'resource "aws_b" "x" {\n = }\n'}
        },
    )
    assert response.status_code == 422
    assert "bad.tf:2" in response.json()["detail"]
    assert "nodes" not in response.json()
    with pytest.raises(CaptureError, match=r"bad\.tf:2"):
        capture_terraform({"bad.tf": 'resource "aws_b" "x" {\n = }\n'})


def test_rejects_bad_request_types_and_duplicates(client: TestClient) -> None:
    assert client.post("/api/capture/terraform", json={"files": {"main.tf": 1}}).status_code == 422
    assert client.post("/api/capture/terraform", json={"files": {}, "other": 1}).status_code == 422
    text = 'resource "aws_a" "x" {}\nresource "aws_a" "x" {}'
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:2" in response.json()["detail"]
    text = 'resource "aws_a" "x" {\n  region = "a"\n  region = "b"\n}'
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert response.status_code == 422
    assert "main.tf:3" in response.json()["detail"]


LONG_MARKER = "Heredoc marker is longer than 200 characters"


def _timed_post(client: TestClient, text: str, limit: float) -> tuple[int, str]:
    start = time.perf_counter()
    response = client.post("/api/capture/terraform", json={"files": {"main.tf": text}})
    assert time.perf_counter() - start < limit
    return response.status_code, response.json().get("detail", "")


@pytest.mark.parametrize("opener", ["<<", "<<-"])
def test_unclosed_heredoc_at_one_megabyte_is_refused_quickly(
    client: TestClient, opener: str
) -> None:
    text = f'resource "a" "b" {{\n x = {opener}' + "A" * 500_000 + "\n" + "line\n" * 99_990 + "}\n"
    assert len(text) <= 1_000_000
    assert _timed_post(client, text, 2) == (422, f"main.tf:2: {LONG_MARKER}")


def test_many_different_unclosed_heredoc_markers(client: TestClient) -> None:
    lines = "".join(f"  v{i} = <<{'M' * 40}{i}\n" for i in range(15_000))
    status, detail = _timed_post(client, 'resource "a" "b" {\n' + lines + "}\n", 5)
    assert status == 422
    assert detail.startswith("main.tf:2: Heredoc ")
    assert detail.endswith("is never closed")


@pytest.mark.parametrize("blank", ["\n", "  \n", "\t \n"])
def test_long_blank_runs_in_heredocs(client: TestClient, blank: str) -> None:
    text = 'resource "a" "b" {\n x = <<EOF\n' + blank * 200_000 + "text\nEOF\n}\n"
    assert _timed_post(client, text, 5) == (422, "main.tf:2: Heredoc has too many blank lines")
    before_close = 'resource "a" "b" {\n x = <<EOF\ntext\n' + blank * 200_000 + "EOF\n}\n"
    assert _timed_post(client, before_close, 5)[0] == 200
    short_run = 'resource "a" "b" {\n x = <<EOF\n' + blank * 1_000 + "text\nEOF\n}\n"
    assert _timed_post(client, short_run, 5)[0] == 200


@pytest.mark.parametrize(
    ("prefix", "line"),
    [
        ("# x = <<NEVER\n// y = <<NEVER\n/* <<NEVER\n */\n", 6),
        ('  a = "<<NEVER \\" <<NEVER"\n', 3),
        ("  a = <<EOF\n<<NEVER\nEOF\n", 5),
        ('  a = "${ {k = "}"}.k }"\n', 3),
        ('  a = "$${ <<NEVER }"\n', 3),
        ('  a = "${<<EOF\nx\nEOF\n}"\n', 6),
    ],
)
def test_heredoc_check_skips_comments_strings_and_bodies(
    client: TestClient, prefix: str, line: int
) -> None:
    valid = 'resource "a" "b" {\n' + prefix + "}\n"
    assert _timed_post(client, valid, 5)[0] == 200
    unclosed = 'resource "a" "b" {\n' + prefix + "  z = <<" + "A" * 200_000 + "\n}\n"
    assert _timed_post(client, unclosed, 2) == (422, f"main.tf:{line}: {LONG_MARKER}")


def test_unclosed_heredoc_inside_template_expression(client: TestClient) -> None:
    text = 'resource "a" "b" {\n x = <<EOF\nline\n${<<' + "A" * 200_000 + "\n}\nEOF\n}\n"
    assert _timed_post(client, text, 2) == (422, f"main.tf:4: {LONG_MARKER}")


def test_unclosed_heredoc_on_a_later_line_of_a_template_expression(client: TestClient) -> None:
    text = 'resource "a" "b" {\n x = <<EOF\nline\n${\n\n <<' + "A" * 200_000 + "\n}\nEOF\n}\n"
    assert _timed_post(client, text, 2) == (422, f"main.tf:6: {LONG_MARKER}")


@pytest.mark.parametrize("opener", ["<<", "<<-"])
def test_blank_lines_after_an_empty_heredoc(client: TestClient, opener: str) -> None:
    head = f'resource "a" "b" {{\n x = {opener}EOF\nEOF\n}}\n'
    text = head + "\n" * 990_000 + "# tail\n"
    assert _timed_post(client, text, 2) == (422, "main.tf:2: Heredoc has too many blank lines")
    assert _timed_post(client, head + "\n" * 300 + "# tail\n", 5)[0] == 200


def test_many_different_empty_heredocs(client: TestClient) -> None:
    text = (
        'resource "a" "b" {\n' + "".join(f" v{i} = <<M{i}\nM{i}\n" for i in range(35_000)) + "}\n"
    )
    assert len(text) <= 1_000_000
    status, detail = _timed_post(client, text, 2)
    assert status == 422
    assert detail.startswith("main.tf:")
    assert detail.endswith(": Too many empty heredocs")
    few = "".join(f" v{i} = <<M{i}\nM{i}\n" for i in range(20))
    rest = "".join(f" x{i} = 1\n" for i in range(20_000))
    assert _timed_post(client, 'resource "a" "b" {\n' + few + rest + "}\n", 5)[0] == 200


def test_unclosed_heredoc_with_windows_line_endings(client: TestClient) -> None:
    text = 'resource "a" "b" {\r\n x = 1\r\n y = <<' + "A" * 200_000 + "\r\nline\r\n}\r\n"
    assert _timed_post(client, text, 2) == (422, f"main.tf:3: {LONG_MARKER}")


def test_heredoc_marker_over_200_characters_is_refused_before_compiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def template(marker: str) -> str:
        return f'resource "a" "b" {{\n x = 1\n y = <<{marker}\nline\n{marker}\n}}\n'

    _check_heredocs(template("M" * 200), "main.tf")

    def refuse_compile(*args: object) -> None:
        raise AssertionError("compiled a pattern from the marker")

    monkeypatch.setattr(re, "compile", refuse_compile)
    with pytest.raises(CaptureError) as error:
        _check_heredocs(template("M" * 201), "main.tf")
    assert str(error.value) == f"main.tf:3: {LONG_MARKER}"


VALID_HEREDOC_FILES = [
    'resource "aws_a" "one" {\n  script = <<EOF\n${aws_b.target.id}\nEOF\n'
    "  other = <<-EOT\n    ${aws_c.other.id}\n    EOT\n}\n"
    'resource "aws_b" "target" {}\nresource "aws_c" "other" {}\n',
    'resource "aws_a" "x" {\n  a = <<EOF\nEOF\n  b = <<my.marker-1\ntext\n\tmy.marker-1\n}\n',
    "# a = <<NEVER\n// b = <<NEVER\n/* c = <<NEVER */\n"
    'resource "aws_a" "x" {\n  a = "<<NEVER"\n  b = "\\"<<NEVER"\n  c = <<EOF\n<<NEVER\nEOF\n}\n',
    'resource "aws_a" "x" {\n  a = "${ {k = "}"}.k }"\n  b = "$${ <<NEVER }"\n'
    '  c = "${<<EOF\nx\nEOF\n}"\n  d = <<EOF\n$${aws_b.target.id}\nEOF\n}\n'
    'resource "aws_b" "target" {}\n',
    'resource "aws_a" "x" {\n  a = join("", [<<EOF\nfirst\n\n\n\nsecond\n'
    + "\n" * 1_000
    + "EOF\n  ])\n}\n",
    'resource "aws_a" "x" {\n  a = <<EOFX\nEOF\nEOFXY\n  EOFX\n}\n',
    'resource "aws_a" "x" {\r\n  a = <<EOF\r\n${aws_b.target.id}\r\nEOF\r\n}\r\n'
    'resource "aws_b" "target" {}\r\n',
    'resource "aws_a" "x" {\n  a = <<-EOT\n' + "    line\n" * 20_000 + "  EOT\n}\n",
    'resource "aws_a" "x" {\n  a = <<EOF\n${"${<<INNER\nx\n  INNER\n}"}\nEOF\n}\n',
    'resource "aws_a" "x" {\n  a = <<EOF\nEOF\n  b = <<NEVER\n  c = <<EOF\nx\nEOF\n}\n',
    'resource "aws_a" "x" {\n  a = <<-EOF\n  EOF\n  b = "${aws_b.target.id}"\n}\n'
    'resource "aws_b" "target" {}\n' + "\n" * 300 + "# tail\n",
    *(
        path.read_text()
        for path in sorted((Path(__file__).parents[2] / "evals" / "cases").glob("*/*.tf"))
    ),
]


@pytest.mark.parametrize("text", VALID_HEREDOC_FILES)
def test_heredoc_check_agrees_with_parser(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    normalized = text.replace("\r\n", "\n") + "\n"
    parses(normalized)
    _check_heredocs(normalized, "main.tf")
    result = capture_terraform_with_warnings({"main.tf": text})
    monkeypatch.setattr(capture, "_check_heredocs", lambda *args: None)
    assert capture_terraform_with_warnings({"main.tf": text}) == result


def _links(files: dict[str, str]) -> tuple[dict[tuple[str, str], dict[str, str]], list[str]]:
    graph, warnings = capture_terraform_with_warnings(files)
    edges = {(edge.source, edge.target): edge.evidence.model_dump() for edge in graph.connections}
    return edges, warnings


def test_link_through_local(client: TestClient) -> None:
    text = """locals { db = aws_db_instance.main.address }
resource "aws_db_instance" "main" {}
resource "aws_ecs_service" "app" { environment = local.db }
"""
    result = client.post("/api/capture/terraform", json={"files": {"main.tf": text}}).json()
    assert result["connections"] == [
        {
            "id": "aws_ecs_service.app -> aws_db_instance.main",
            "source": "aws_ecs_service.app",
            "target": "aws_db_instance.main",
            "evidence": {"source": "main.tf:3 via local.db at main.tf:1", "status": "observed"},
            "kind": "needs",
            "kind_status": "inferred",
        }
    ]
    assert result["warnings"] == []


def test_links_through_chained_locals_in_expressions_and_files() -> None:
    files = {
        "app/locals.tf": """locals {
  url = "https://${local.host}/"
}
locals {
  host = upper(one(local.hosts))
  hosts = [lookup({ a = aws_x.db.address }, "a")]
  doc = <<EOT
${local.url}
EOT
}
""",
        "app/main.tf": """resource "aws_x" "db" {}
resource "aws_x" "app" {
  a = local.url
  b = format("%s", local.doc)
}
""",
    }
    edges, warnings = _links(files)
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": "app/main.tf:3 via local.url at app/locals.tf:2",
            "status": "observed",
        }
    }
    assert warnings == []


def test_locals_of_one_folder_are_not_visible_in_another() -> None:
    files = {
        "one/main.tf": 'locals { db = aws_x.db.id }\nresource "aws_x" "db" {}\n',
        "two/main.tf": 'resource "aws_x" "app" { a = local.db }\n',
        "main.tf": 'resource "aws_x" "root" { a = local.db }\n',
    }
    edges, warnings = _links(files)
    assert edges == {}
    assert warnings == [
        "main.tf:1: local.db is not defined",
        "two/main.tf:1: local.db is not defined",
    ]


def test_local_map_key_is_followed_only_when_it_can_be_told() -> None:
    text = """locals {
  settings = { db = aws_x.db.id, "cache" = aws_x.cache.id, 1 = aws_x.one.id }
  dynamic = { (var.name) = aws_x.db.id, other = aws_x.cache.id }
  list = [aws_x.db.id, aws_x.cache.id]
}
resource "aws_x" "db" {}
resource "aws_x" "cache" {}
resource "aws_x" "one" {}
resource "aws_x" "by_name" { a = local.settings.db }
resource "aws_x" "by_index" { a = local.settings["cache"] }
resource "aws_x" "by_number" { a = local.settings["1"] }
resource "aws_x" "by_variable" { a = local.settings[var.key] }
resource "aws_x" "from_dynamic" { a = local.dynamic.other }
resource "aws_x" "from_list" { a = local.list[0] }
resource "aws_x" "missing_key" { a = local.settings.nope }
resource "aws_x" "whole" { a = local.list }
"""
    edges, warnings = _links({"main.tf": text})
    assert {key: value["status"] for key, value in edges.items()} == {
        ("aws_x.by_name", "aws_x.db"): "observed",
        ("aws_x.by_index", "aws_x.cache"): "observed",
        ("aws_x.by_number", "aws_x.one"): "observed",
        ("aws_x.by_variable", "aws_x.db"): "inferred",
        ("aws_x.by_variable", "aws_x.cache"): "inferred",
        ("aws_x.by_variable", "aws_x.one"): "inferred",
        ("aws_x.from_dynamic", "aws_x.db"): "inferred",
        ("aws_x.from_dynamic", "aws_x.cache"): "inferred",
        ("aws_x.from_list", "aws_x.db"): "inferred",
        ("aws_x.from_list", "aws_x.cache"): "inferred",
        ("aws_x.whole", "aws_x.db"): "observed",
        ("aws_x.whole", "aws_x.cache"): "observed",
    }
    assert warnings == ["main.tf:15: local.settings has no key nope"]


def test_circular_missing_and_resourceless_locals_warn_without_failing() -> None:
    text = """locals {
  a = local.b
  b = [local.a, aws_x.db.id]
  self = local.self
  broken = local.nothing
  tags = { team = "core", region = var.region }
}
resource "aws_x" "db" {}
resource "aws_x" "app" {
  a = local.a
  b = local.missing
  c = local.tags
  d = local.broken
}
"""
    edges, warnings = _links({"main.tf": text})
    assert edges == {}
    assert warnings == [
        "main.tf:2: local.a is circular",
        "main.tf:4: local.self is circular",
        "main.tf:5: local.nothing is not defined",
        "main.tf:11: local.missing is not defined",
    ]


def test_direct_link_wins_over_link_through_local() -> None:
    text = """locals { db = aws_x.db.id }
resource "aws_x" "db" {}
resource "aws_x" "app" {
  a = local.db
  b = aws_x.db.arn
}
"""
    edges, warnings = _links({"main.tf": text})
    assert edges == {("aws_x.app", "aws_x.db"): {"source": "main.tf:5", "status": "observed"}}
    assert warnings == []


def test_observed_link_through_local_wins_over_inferred() -> None:
    text = """locals { s = { db = aws_x.db.id } }
resource "aws_x" "db" {}
resource "aws_x" "app" {
  a = local.s[var.key]
  b = local.s.db
}
"""
    edges, _ = _links({"main.tf": text})
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": "main.tf:5 via local.s at main.tf:1",
            "status": "observed",
        }
    }


def test_duplicate_local_is_refused() -> None:
    with pytest.raises(CaptureError, match=r"b\.tf:1: Duplicate local db"):
        capture_terraform({"a.tf": "locals { db = 1 }\n", "b.tf": "locals { db = 2 }\n"})


def test_long_chain_of_locals_is_fast() -> None:
    count = 2_000
    lines = [f"  l{index} = local.l{index + 1}\n" for index in range(count - 1)]
    text = (
        "locals {\n"
        + "".join(lines)
        + f"  l{count - 1} = aws_x.db.id\n}}\n"
        + 'resource "aws_x" "db" {}\nresource "aws_x" "app" { a = local.l0 }\n'
    )
    start = time.perf_counter()
    edges, warnings = _links({"main.tf": text})
    assert time.perf_counter() - start < 5
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": f"main.tf:{count + 4} via local.l0 at main.tf:2",
            "status": "observed",
        }
    }
    assert warnings == []


def test_too_many_links_through_locals_are_refused() -> None:
    count = 400
    resources = "".join(
        f'resource "aws_x" "r{index}" {{ a = local.all }}\n' for index in range(count)
    )
    text = resources + "locals { all = [" + ", ".join(f"aws_x.r{i}" for i in range(count)) + "] }\n"
    with pytest.raises(CaptureError, match="Too many links through locals"):
        capture_terraform({"main.tf": text})


def test_parentheses_around_local_follow_only_the_key() -> None:
    text = """locals { settings = { db = aws_x.db.id, cache = aws_x.cache.id } }
resource "aws_x" "db" {}
resource "aws_x" "cache" {}
resource "aws_x" "app" { a = (local.settings).db }
resource "aws_x" "nested" { a = ((local.settings)).cache }
"""
    edges, warnings = _links({"main.tf": text})
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": "main.tf:4 via local.settings at main.tf:1",
            "status": "observed",
        },
        ("aws_x.nested", "aws_x.cache"): {
            "source": "main.tf:5 via local.settings at main.tf:1",
            "status": "observed",
        },
    }
    assert warnings == []


def test_number_keys_with_several_digits_and_signs() -> None:
    text = """locals {
  m = { 12 = aws_x.twelve.id, 1 = aws_x.one.id, -3 = aws_x.minus.id, 007 = aws_x.seven.id }
}
resource "aws_x" "twelve" {}
resource "aws_x" "one" {}
resource "aws_x" "minus" {}
resource "aws_x" "seven" {}
resource "aws_x" "by_string" { a = local.m["12"] }
resource "aws_x" "by_number" { a = local.m[12] }
resource "aws_x" "by_negative_string" { a = local.m["-3"] }
resource "aws_x" "by_negative_number" { a = local.m[-3] }
resource "aws_x" "by_leading_zero" { a = local.m["7"] }
resource "aws_x" "missing" { a = local.m["-1"] }
"""
    edges, warnings = _links({"main.tf": text})
    assert {key: value["status"] for key, value in edges.items()} == {
        ("aws_x.by_string", "aws_x.twelve"): "observed",
        ("aws_x.by_number", "aws_x.twelve"): "observed",
        ("aws_x.by_negative_string", "aws_x.minus"): "observed",
        ("aws_x.by_negative_number", "aws_x.minus"): "observed",
        ("aws_x.by_leading_zero", "aws_x.seven"): "observed",
    }
    assert warnings == ["main.tf:13: local.m has no key -1"]


def test_traversal_that_cannot_be_followed_fully_is_inferred() -> None:
    text = """locals {
  m = { pool = { a = aws_x.db.id, b = aws_x.cache.id }, other = aws_x.other.id }
  items = [{ db = aws_x.db.id }, { db = aws_x.cache.id }]
  chained = local.m.pool[var.i]
  splat = local.items[*].db
  further = local.chained
}
resource "aws_x" "db" {}
resource "aws_x" "cache" {}
resource "aws_x" "other" {}
resource "aws_x" "by_variable" { a = local.m.pool[var.i] }
resource "aws_x" "by_attribute" { a = local.m.pool.a }
resource "aws_x" "full_splat" { a = local.items[*].db }
resource "aws_x" "attr_splat" { a = local.items.*.db }
resource "aws_x" "through_chain" { a = local.further }
resource "aws_x" "through_splat" { a = "${local.splat}" }
"""
    edges, warnings = _links({"main.tf": text})
    assert {key: value["status"] for key, value in edges.items()} == {
        ("aws_x.by_variable", "aws_x.db"): "inferred",
        ("aws_x.by_variable", "aws_x.cache"): "inferred",
        ("aws_x.by_attribute", "aws_x.db"): "inferred",
        ("aws_x.by_attribute", "aws_x.cache"): "inferred",
        ("aws_x.full_splat", "aws_x.db"): "inferred",
        ("aws_x.full_splat", "aws_x.cache"): "inferred",
        ("aws_x.attr_splat", "aws_x.db"): "inferred",
        ("aws_x.attr_splat", "aws_x.cache"): "inferred",
        ("aws_x.through_chain", "aws_x.db"): "inferred",
        ("aws_x.through_chain", "aws_x.cache"): "inferred",
        ("aws_x.through_splat", "aws_x.db"): "inferred",
        ("aws_x.through_splat", "aws_x.cache"): "inferred",
    }
    assert warnings == []


def test_traversal_of_an_expression_built_from_locals_is_inferred() -> None:
    text = """locals {
  s = { db = aws_x.db.id, cache = aws_x.cache.id }
  t = { db = aws_x.other.id }
}
resource "aws_x" "db" {}
resource "aws_x" "cache" {}
resource "aws_x" "other" {}
resource "aws_x" "by_try" { a = try(local.s, {}).db }
resource "aws_x" "by_condition" { a = (true ? local.s.db : local.t.db).id }
resource "aws_x" "by_tuple" { a = [local.s][0].db }
resource "aws_x" "by_key" { a = lookup(local.s, "db")[local.t.db] }
"""
    edges, warnings = _links({"main.tf": text})
    assert {key: value["status"] for key, value in edges.items()} == {
        ("aws_x.by_try", "aws_x.db"): "inferred",
        ("aws_x.by_try", "aws_x.cache"): "inferred",
        ("aws_x.by_condition", "aws_x.db"): "inferred",
        ("aws_x.by_condition", "aws_x.other"): "inferred",
        ("aws_x.by_tuple", "aws_x.db"): "inferred",
        ("aws_x.by_tuple", "aws_x.cache"): "inferred",
        ("aws_x.by_key", "aws_x.db"): "inferred",
        ("aws_x.by_key", "aws_x.cache"): "inferred",
        ("aws_x.by_key", "aws_x.other"): "observed",
    }
    assert warnings == []


def test_long_traversal_is_read_once(client: TestClient) -> None:
    text = 'resource "aws_x" "db" {}\nresource "aws_x" "app" {\n  v = aws_x.db' + ".x" * 100_000
    status, detail = _timed_post(client, text + "\n}\n", 20)
    assert (status, detail) == (422, "main.tf:1: Terraform nesting is too deep")


def test_link_through_local_names_the_line_of_the_local() -> None:
    text = """locals { settings = { db = aws_x.db.id } }
resource "aws_x" "db" {}
resource "aws_x" "app" {
  a = (
    local.settings
  ).db
}
"""
    edges, warnings = _links({"main.tf": text})
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": "main.tf:5 via local.settings at main.tf:1",
            "status": "observed",
        }
    }
    assert warnings == []


def test_local_used_only_as_an_index_stays_observed() -> None:
    text = """locals { keys = { db = aws_x.db.id } }
resource "aws_x" "db" {}
resource "aws_x" "app" { a = aws_x.items[local.keys.db].id }
"""
    edges, warnings = _links({"main.tf": text})
    assert edges == {
        ("aws_x.app", "aws_x.db"): {
            "source": "main.tf:3 via local.keys at main.tf:1",
            "status": "observed",
        }
    }
    assert warnings == []
