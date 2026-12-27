from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from archmorph.catalog import router as catalog_router

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


def create_app(web_dist: Path = WEB_DIST) -> FastAPI:
    app = FastAPI(title="Archmorph", version="0.1.0")
    app.include_router(catalog_router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if web_dist.is_dir():
        app.mount("/", StaticFiles(directory=web_dist, html=True), name="web")
    return app


app = create_app()
