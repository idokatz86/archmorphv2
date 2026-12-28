from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from pkgutil import iter_modules

from fastapi import APIRouter, FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.routing import Match, Mount
from starlette.types import Scope

from archmorph.a2a_server import create_a2a_routes
from archmorph.access import AllowedUsers
from archmorph.errors import configure_error_handling, is_api
from archmorph.mcp_server import create_mcp_app

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class WebMount(Mount):
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] in ("http", "websocket") and is_api(scope):
            return Match.NONE, {}
        return super().matches(scope)


def include_features(app: FastAPI) -> None:
    """Add the `router` of every feature module, so features never edit this file."""
    for module in iter_modules([str(Path(__file__).parent)]):
        if module.name != "app":
            router = getattr(import_module(f"archmorph.{module.name}"), "router", None)
            if isinstance(router, APIRouter):
                app.include_router(router)


def create_app(web_dist: Path = WEB_DIST) -> FastAPI:
    mcp_app = create_mcp_app()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(title="Archmorph", version="0.1.0", lifespan=lifespan)
    configure_error_handling(app)
    app.add_middleware(AllowedUsers)  # Added last, so it runs first.

    include_features(app)
    app.router.routes.extend(create_a2a_routes())
    app.router.routes.extend(mcp_app.routes)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if web_dist.is_dir():
        app.router.routes.append(
            WebMount("/", app=StaticFiles(directory=web_dist, html=True), name="web")
        )
    return app


app = create_app()
