import time
from html.parser import HTMLParser
from typing import Any

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app
from archmorph.capture import capture_terraform
from archmorph.graph import Graph
from archmorph.report import ReportRequest, write_report

SHOP = """resource "aws_lb" "front_door" {}
resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.front_door.arn
  default_action { target_group_arn = aws_lb_target_group.shop.arn }
}
resource "aws_lb_target_group" "shop" {}
resource "aws_ecs_service" "shop" {
  load_balancer { target_group_arn = aws_lb_target_group.shop.arn }
  environment = [aws_db_instance.orders.address, aws_db_instance.ledger.address]
}
resource "aws_db_instance" "orders" {
  engine            = "mysql"
  availability_zone = "eu-west-1a"
}
resource "aws_db_instance" "ledger" { engine = "oracle-ee" }
resource "aws_security_group" "admin" {
  ingress {
    protocol    = "tcp"
    from_port   = 22
    to_port     = 22
    cidr_blocks = ["0.0.0.0/0"]
  }
}
resource "random_id" "suffix" {}
"""


class _Page(HTMLParser):
    """Collects the words, the tags, the anchors and what links to them."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.words: list[str] = []
        self.tags: list[str] = []
        self.ids: list[str] = []
        self.links: list[str] = []
        self.attributes: list[str] = []
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        for name, value in attrs:
            self.attributes.append(name)
            if name == "id":
                self.ids.append(value or "")
            if name == "href":
                self.links.append(value or "")

    def handle_data(self, data: str) -> None:
        self.words.append(data)

    @property
    def text(self) -> str:
        return " ".join("".join(self.words).split())


def page(text: str = SHOP, **extra: Any) -> _Page:
    graph = capture_terraform({"main.tf": text})
    return _Page(write_report(ReportRequest(graph=graph, **extra)))


def test_the_conclusion_comes_first_and_says_what_decides() -> None:
    text = page(target_cloud="azure", title="Web shop").text
    conclusion = text[text.index("Conclusion") : text.index("What stops, and")]
    assert "If Ledger stops, 4 stop with it. The system has 7 other parts." in conclusion
    assert "1 part is open to the internet: Admin (port 22)." in conclusion
    # The listener, the target group and the random name need no decision of their own.
    assert "1 needs a decision and 3 go with another part." in conclusion
    assert text.index("Conclusion") < text.index("What do we not know?") < text.index("Sources")


def test_every_number_leads_to_a_source_and_every_source_is_used() -> None:
    report = page(target_cloud="gcp")
    cited = {link.removeprefix("#") for link in report.links if link.startswith("#")}
    sources = {item for item in report.ids if item.startswith("s")}
    assert cited == sources
    assert len(sources) > 10
    assert "Shop (Amazon ECS on AWS Fargate) stops: it needs Ledger [" in report.text
    assert "main.tf:9" in report.text
    assert any(link.startswith("https://cloud.google.com/") for link in report.links)


def test_a_move_names_the_engine_that_has_no_match() -> None:
    text = page(target_cloud="azure").text
    assert "Ledger (Amazon RDS for Oracle). This database runs Oracle" in text
    assert "Amazon RDS for MySQL becomes Azure Database for MySQL" in text
    assert "Suffix: Belongs to Terraform and works in any cloud." in text


def test_without_a_target_nothing_is_said_about_a_move() -> None:
    text = page().text
    assert "Moving" not in text
    assert "What changes in" not in text


def test_a_place_does_not_count_a_part_twice() -> None:
    text = page().text
    # The database, and the four parts that need it. The other three have no place.
    assert "Zoneeu-west-1a500" in text.replace(" ", "")


def test_what_is_not_known_is_said() -> None:
    text = page(
        """resource "aws_db_instance" "db" { publicly_accessible = var.open }
resource "aws_s3_bucket" "files" { depends_on = [aws_db_instance.db] }
resource "acme_thing" "odd" {}
""",
        warnings=["main.tf:9: module block was not expanded"],
    ).text
    assert "The app does not know the type of Odd." in text
    assert "does not say why Files is linked to Db" in text
    assert "The public access of Db could not be read" in text
    assert "module block was not expanded" in text
    assert "does not say which database Db is. This report assumes PostgreSQL." in text
    assert "7 open points could change this answer." in text
    assert "Odd acme_thing" in text.replace("Odd", "Odd ").replace("  ", " ")


def test_names_from_a_file_cannot_add_anything_to_the_page() -> None:
    bad = "<script>alert(1)</script>\u202e\"'><img src=x onerror=alert(1)>"
    evidence = {"source": f"javascript:alert(1) {bad}", "status": "observed"}
    parts = [
        {"id": f"{bad}{n}", "name": bad, "kind": kind, "provider": "aws", "evidence": evidence}
        for n, kind in enumerate(("aws_db_instance", "aws_ecs_service", bad))
    ]
    link = {"id": "l", "source": parts[1]["id"], "target": parts[0]["id"], "evidence": evidence}
    graph = Graph.model_validate({"nodes": parts, "connections": [link]})
    request = ReportRequest(graph=graph, target_cloud="azure", title=bad, warnings=[bad])
    html = write_report(request)
    report = _Page(html)
    assert not {"script", "img", "iframe", "link", "object"} & set(report.tags)
    assert not [name for name in report.attributes if name.startswith("on")]
    assert all(link.startswith(("#s", "https://")) for link in report.links)
    assert "\u202e" not in html
    assert "default-src 'none'" in html


def test_a_design_of_the_largest_size_is_written_in_time() -> None:
    evidence = {"source": "main.tf:1", "status": "observed"}
    nodes = [
        {"id": f"n{n}", "name": f"n{n}", "kind": "aws_ecs_service", "provider": "aws"}
        | {"region": f"r{n % 50}", "evidence": evidence}
        for n in range(2000)
    ]
    links = [
        {"id": f"l{n}", "source": f"n{n + 1}", "target": f"n{n}", "evidence": evidence}
        for n in range(1999)
    ]
    graph = Graph.model_validate({"nodes": nodes, "connections": links})
    start = time.perf_counter()
    report = _Page(write_report(ReportRequest(graph=graph, target_cloud="azure")))
    assert time.perf_counter() - start < 6
    assert "We tested the 200 parts with the most links, out of 2,000." in report.text
    assert "svg" not in report.tags


def test_an_empty_design_still_gives_an_honest_report() -> None:
    text = _Page(write_report(ReportRequest(graph=Graph()))).text
    assert "No single part takes another one down, as far as the design says." in text


def test_a_network_is_left_out_of_the_test_and_the_conclusion_says_so() -> None:
    text = page("""resource "aws_subnet" "a" {}
resource "aws_instance" "web" { subnet_id = aws_subnet.a.id }
resource "aws_instance" "jobs" { subnet_id = aws_subnet.a.id }
""").text
    assert "Apart from networks, permissions and groups, no single part takes" in text
    assert "Web runs in A [" in text


def test_rest_returns_one_file() -> None:
    graph = capture_terraform({"main.tf": SHOP}).model_dump(mode="json")
    client = TestClient(create_app())
    response = client.post("/api/report", json={"graph": graph, "title": "Web shop"})
    assert response.status_code == 200
    assert response.json()["name"] == "decision-report.html"
    assert response.json()["html"].startswith("<!doctype html>")
    assert client.post("/api/report", json={"graph": graph, "title": "x" * 101}).status_code == 422


def part(name: str, **extra: Any) -> dict[str, Any]:
    evidence = {"source": "main.tf:1", "status": "observed"}
    return {
        "id": name,
        "name": name,
        "kind": "aws_ecs_service",
        "provider": "aws",
        "evidence": evidence,
        **extra,
    }


def text_of(nodes: list[dict[str, Any]], **extra: Any) -> str:
    graph = Graph.model_validate({"nodes": nodes})
    return _Page(write_report(ReportRequest(graph=graph, **extra))).text


def test_a_source_that_only_looks_like_an_address_is_text() -> None:
    evidence = {"source": "https://[bad", "status": "observed"}
    assert "https://[bad" in text_of([part("a", evidence=evidence)])


def test_places_that_were_not_tested_are_named() -> None:
    azure = part("vm", kind="azurerm_linux_virtual_machine", provider="azure", zones=["1"])
    many = [part(f"p{n}", region=f"r{n}") for n in range(23)]
    text = text_of([azure, *many])
    assert "The failure of one Azure zone was not tested." in text
    assert "3 more places were not tested." in text


def test_open_points_that_are_not_shown_still_count() -> None:
    warnings = [f"main.tf:{n}: not read" for n in range(200)]
    text = text_of([part("a", region="eu-west-1", settings=[])], warnings=warnings)
    assert "200 open points could change this answer." in text
    assert "And 180 warnings from reading the files." in text
    nodes = [part("a", region="eu-west-1", settings=[])]
    text = text_of(nodes, warnings=warnings, warning_count=250)
    assert "250 open points could change this answer." in text
    text = text_of(nodes, warning_count=10)
    assert "10 open points could change this answer." in text
    assert "10 warnings from reading the files." in text
    assert "For 1 part we have no settings" in text_of([part("a", region="eu-west-1")])


def test_a_move_says_what_to_set_again_and_for_which_part() -> None:
    settings = [
        {"name": "encryption", "value": True, "source": "main.tf:3"},
        {"name": "backup_retention_days", "value": 7, "source": "main.tf:4"},
    ]
    nodes = [
        part("orders", kind="azurerm_postgresql_flexible_server", provider="azure")
        | {"settings": settings},
        part("users", kind="azurerm_postgresql_flexible_server", provider="azure")
        | {"settings": settings[:1]},
    ]
    text = text_of(nodes, target_cloud="aws")
    assert "Choose a place for every part that moves." in text
    assert "backup retention of Orders; encryption of Orders and Users; engine of Orders" in text


@pytest.mark.parametrize("address", ["0.0.0.0/0", "::/0", "0:0:0:0:0:0:0:0/0", "*", "Internet"])
def test_every_way_to_write_all_addresses_is_the_internet(address: str) -> None:
    rule = {"name": "inbound_rule", "value": address, "ports": "all", "source": "main.tf:2"}
    text = text_of([part("web", settings=[rule])])
    assert "1 part is open to the internet: Web (all ports)." in text
    closed = rule | {"value": "10.0.0.0/8"}
    assert "We found nothing that is open" in text_of([part("web", settings=[closed])])


def test_a_blank_place_does_not_stop_the_report() -> None:
    assert "1 more place was not tested." in text_of([part("a", region="  ")])


def test_a_link_that_was_worked_out_says_so() -> None:
    link = {"id": "l", "source": "front", "target": "shop", "kind": "sends_to"}
    evidence = {"source": "picture.png: arrow", "status": "inferred"}
    data = {"nodes": [part("front"), part("shop")], "connections": [link | {"evidence": evidence}]}
    text = _Page(write_report(ReportRequest(graph=Graph.model_validate(data)))).text
    assert "Front stops: it sends requests to Shop (worked out, not read) [1]." in text
    assert "1 link was worked out, not read. A person should confirm this." in text


def test_the_picture_says_what_it_leaves_out_and_the_links_are_text() -> None:
    evidence = {"source": "main.tf:5", "status": "observed"}
    link = {"id": "l", "source": "shop", "target": "db", "evidence": evidence}
    data = {"nodes": [part("shop"), part("db"), part("alone")], "connections": [link]}
    text = _Page(write_report(ReportRequest(graph=Graph.model_validate(data)))).text
    assert "1 other part is not in the picture." in text
    assert "Shop needs Db [" in text[text.index("How the parts are linked") :]
