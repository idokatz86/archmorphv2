import logging
from collections.abc import Awaitable, Callable, Mapping
from http import HTTPStatus
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette._utils import get_route_path
from starlette.exceptions import HTTPException
from starlette.routing import Match, Mount
from starlette.types import Scope

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"
logger = logging.getLogger(__name__)


def is_api(scope: Scope) -> bool:
    return get_route_path(scope).startswith("/api/")


class WebMount(Mount):
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        if scope["type"] in ("http", "websocket") and is_api(scope):
            return Match.NONE, {}
        return super().matches(scope)


def problem(
    request: Request, status: int, detail: str, headers: Mapping[str, str] | None = None
) -> JSONResponse:
    request.state.problem_generated = True
    headers = {
        name: value
        for name, value in (headers or {}).items()
        if name.lower()
        not in ("content-type", "content-length", "content-encoding", "content-range", "etag")
    }
    try:
        title = HTTPStatus(status).phrase
    except ValueError:
        title = "Error"
    return JSONResponse(
        status_code=status,
        content={
            "type": "about:blank",
            "title": title,
            "status": status,
            "detail": detail,
            "request_id": request.state.request_id,
        },
        headers=headers,
        media_type="application/problem+json",
    )


def create_app(web_dist: Path = WEB_DIST) -> FastAPI:
    app = FastAPI(title="Archmorph", version="0.1.0")

    @app.middleware("http")
    async def api_request_id(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if not is_api(request.scope):
            return await call_next(request)
        request.state.request_id = uuid4().hex
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Unexpected API error (request_id=%s)", request.state.request_id)
            response = problem(request, 500, "An unexpected error occurred.")
        if response.status_code >= 400 and not getattr(request.state, "problem_generated", False):
            response = problem(
                request,
                response.status_code,
                "The request could not be completed.",
                response.headers,
            )
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> Response:
        if not is_api(request.scope):
            return await http_exception_handler(request, exc)
        detail = (
            exc.detail
            if isinstance(exc.detail, str) and exc.status_code < 500
            else "The request could not be completed."
        )
        return problem(request, exc.status_code, detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> Response:
        if not is_api(request.scope):
            return await request_validation_exception_handler(request, exc)
        return problem(request, 422, "Request validation failed.")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    if web_dist.is_dir():
        app.router.routes.append(
            WebMount("/", app=StaticFiles(directory=web_dist, html=True), name="web")
        )
    return app


app = create_app()
