from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from archmorph.app import create_app


def test_api_works_without_a_web_build(tmp_path: Path) -> None:
    client = TestClient(create_app(tmp_path / "missing"))

    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 404


def test_web_build_does_not_hide_the_api(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Archmorph</h1>")
    client = TestClient(create_app(tmp_path))

    assert "Archmorph" in client.get("/").text
    assert client.get("/api/health").json() == {"status": "ok"}


@pytest.mark.parametrize("with_web_build", [False, True])
def test_api_errors_and_request_ids(tmp_path: Path, with_web_build: bool) -> None:
    if with_web_build:
        (tmp_path / "index.html").write_text("<h1>Archmorph</h1>")
        (tmp_path / "404.html").write_text("Web not found")
        (tmp_path / "api").mkdir()
        (tmp_path / "api" / "missing").write_text("Not an API response")
    app = create_app(tmp_path if with_web_build else tmp_path / "missing")

    class Input(BaseModel):
        count: int
        name: str

        @field_validator("name")
        @classmethod
        def validate_name(cls, value: str) -> str:
            raise ValueError(f"Invalid name: {value}")

    @app.post("/api/input")
    def validate_input(value: Input) -> dict[str, int]:
        return {"count": value.count}

    @app.get("/api/fail")
    def fail() -> None:
        raise RuntimeError("private diagnostic")

    @app.get("/api/forbidden")
    def forbidden() -> None:
        raise HTTPException(
            status_code=403, detail="Access denied", headers={"Content-Type": "application/json"}
        )

    @app.get("/api/limited")
    def limited() -> JSONResponse:
        return JSONResponse({"message": "try again"}, status_code=429, headers={"Retry-After": "5"})

    @app.get("/api/problem")
    def incomplete_problem() -> JSONResponse:
        return JSONResponse(
            {"detail": "incomplete"}, status_code=400, media_type="application/problem+json"
        )

    client = TestClient(app, raise_server_exceptions=False)
    responses = [
        (client.get("/api/missing"), 404),
        (client.post("/api/health"), 405),
        (
            client.post("/api/input", json={"count": "sensitive-count", "name": "sensitive-name"}),
            422,
        ),
        (client.get("/api/fail"), 500),
        (client.get("/api/forbidden"), 403),
        (client.get("/api/limited"), 429),
        (client.get("/api/problem"), 400),
    ]
    for response, status in responses:
        assert response.status_code == status
        assert response.headers["content-type"] == "application/problem+json"
        body = response.json()
        assert body["type"]
        assert body["title"]
        assert body["status"] == status
        assert isinstance(body["detail"], str) and body["detail"]
        assert body["request_id"] == response.headers["x-request-id"]
        assert "private diagnostic" not in response.text
    assert responses[1][0].headers["allow"] == "GET"
    validation = responses[2][0]
    assert validation.json()["errors"] == [
        {"field": "body.count", "message": "Must be an integer."},
        {"field": "body.name", "message": "Invalid value."},
    ]
    assert "sensitive-count" not in validation.text
    assert "sensitive-name" not in validation.text
    missing = client.post("/api/input", json={})
    assert missing.json()["errors"] == [
        {"field": "body.count", "message": "Field required."},
        {"field": "body.name", "message": "Field required."},
    ]
    malformed = client.post(
        "/api/input",
        content='{"count": "sensitive-input"',
        headers={"Content-Type": "application/json"},
    )
    assert malformed.json()["errors"][0]["message"] == "Invalid JSON."
    assert "sensitive-input" not in malformed.text
    assert responses[4][0].json()["detail"] == "Access denied"
    assert responses[5][0].headers["retry-after"] == "5"
    first_id = client.get("/api/health", headers={"X-Request-ID": "untrusted"}).headers[
        "x-request-id"
    ]
    assert first_id != "untrusted"
    assert first_id != client.get("/api/health").headers["x-request-id"]
    assert client.get("/").status_code == (200 if with_web_build else 404)
    if with_web_build:
        assert client.get("/").text == "<h1>Archmorph</h1>"
        assert client.get("/missing").text == "Web not found"


def test_unexpected_api_error_is_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    app = create_app(tmp_path / "missing")

    @app.get("/api/fail")
    def fail() -> None:
        raise RuntimeError("private diagnostic")

    response = TestClient(app, raise_server_exceptions=False).get("/api/fail")

    assert response.status_code == 500
    assert "private diagnostic" in caplog.text


def test_feature_routes_are_found_automatically() -> None:
    paths = create_app(Path("missing")).openapi()["paths"]

    assert "/api/stress/failure" in paths
    assert "/api/compare" in paths
