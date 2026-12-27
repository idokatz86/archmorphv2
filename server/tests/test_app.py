from pathlib import Path

from fastapi.testclient import TestClient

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
