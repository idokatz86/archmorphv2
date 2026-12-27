from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.routing import Match, Mount
from starlette.types import Scope

from archmorph.capture import router as capture_router
from archmorph.compare import router as compare_router
from archmorph.errors import configure_error_handling, is_api
from archmorph.stress import router as stress_router

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class WebMount(Mount):
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] in ("http", "websocket") and is_api(scope):
            return Match.NONE, {}
        return super().matches(scope)


def create_app(web_dist: Path = WEB_DIST) -> FastAPI:
    app = FastAPI(title="Archmorph", version="0.1.0")
    configure_error_handling(app)
    app.include_router(capture_router)
    app.include_router(compare_router)
    app.include_router(stress_router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if web_dist.is_dir():
        app.router.routes.append(
            WebMount("/", app=StaticFiles(directory=web_dist, html=True), name="web")
        )
    return app


app = create_app()
