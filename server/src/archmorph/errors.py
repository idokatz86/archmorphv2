import logging
from collections.abc import Awaitable, Callable, Mapping
from http import HTTPStatus
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException
from starlette.types import Scope

from archmorph.graph import LIMIT_ERROR

logger = logging.getLogger(__name__)

VALIDATION_MESSAGES = {
    "missing": "Field required.",
    "int_parsing": "Must be an integer.",
    "int_type": "Must be an integer.",
    "string_type": "Must be a string.",
    "float_parsing": "Must be a number.",
    "float_type": "Must be a number.",
    "bool_parsing": "Must be a boolean.",
    "bool_type": "Must be a boolean.",
    "list_type": "Must be a list.",
    "dict_type": "Must be an object.",
    "model_type": "Must be an object.",
    "model_attributes_type": "Must be an object.",
    "json_invalid": "Invalid JSON.",
    "literal_error": "Must be an allowed value.",
    "enum": "Must be an allowed value.",
    "extra_forbidden": "Unexpected field.",
    "string_too_short": "String is too short.",
    "string_too_long": "String is too long.",
    "string_pattern_mismatch": "String does not match the required pattern.",
    "too_short": "Collection is too short.",
    "too_long": "Collection is too long.",
    "greater_than": "Must be greater than the minimum.",
    "greater_than_equal": "Must be at least the minimum.",
    "less_than": "Must be less than the maximum.",
    "less_than_equal": "Must be at most the maximum.",
}


def is_api(scope: Scope) -> bool:
    path: str = scope["path"]
    return path.startswith("/api/")


def problem(
    request: Request,
    status: int,
    detail: str,
    headers: Mapping[str, str] | None = None,
    errors: list[dict[str, str]] | None = None,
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
    content = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "request_id": request.state.request_id,
    }
    if errors is not None:
        content["errors"] = errors
    return JSONResponse(
        status_code=status,
        content=content,
        headers=headers,
        media_type="application/problem+json",
    )


def configure_error_handling(app: FastAPI) -> None:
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
        errors = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "message": error["msg"]
                if error["type"] == LIMIT_ERROR
                else VALIDATION_MESSAGES.get(error["type"], "Invalid value."),
            }
            for error in exc.errors()
        ]
        detail = next(
            (error["msg"] for error in exc.errors() if error["type"] == LIMIT_ERROR),
            "Request validation failed.",
        )
        return problem(request, 422, detail, errors=errors)
