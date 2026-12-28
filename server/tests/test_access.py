from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from archmorph.app import create_app

HEADER = "X-MS-CLIENT-PRINCIPAL-ID"
PATHS = [
    "/",
    "/api/health",
    "/api/catalog",
    "/mcp",
    "/a2a",
    "/.well-known/agent-card.json",
    "/docs",
]


def client(tmp_path: Path) -> TestClient:
    (tmp_path / "index.html").write_text("web app")
    return TestClient(create_app(tmp_path))


def test_everyone_may_use_a_server_without_a_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ARCHMORPH_ALLOWED_USER_IDS", raising=False)
    assert client(tmp_path).get("/api/health").status_code == 200


def test_a_listed_person_gets_in(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARCHMORPH_ALLOWED_USER_IDS", "7, 42")
    for path in ("/", "/api/health"):
        assert client(tmp_path).get(path, headers={HEADER: "42"}).status_code == 200


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("user", [None, "", "4", "421", "42,7", " "])
def test_everyone_else_is_refused_on_every_path(
    path: str, user: str | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ARCHMORPH_ALLOWED_USER_IDS", "7,42")
    headers = {} if user is None else {HEADER: user}
    for method in ("GET", "POST"):
        response = client(tmp_path).request(method, path, headers=headers)
        assert response.status_code == 403
        assert "may not use" in response.json()["detail"]
        assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_a_repeated_header_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARCHMORPH_ALLOWED_USER_IDS", "42")
    response = client(tmp_path).get("/", headers=[(HEADER, "42"), (HEADER, "1")])
    assert response.status_code == 403


@pytest.mark.parametrize("value", ["", " , "])
def test_an_empty_list_lets_nobody_in(
    value: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ARCHMORPH_ALLOWED_USER_IDS", value)
    assert client(tmp_path).get("/", headers={HEADER: ""}).status_code == 403
