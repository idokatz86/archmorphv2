"""Lets only listed people in when Azure Container Apps handles the sign-in.

GitHub sign-in accepts every GitHub account, so the app has to check who it is. Container Apps
sets the header after sign-in and removes any that a client sends. Do not set the variable on a
server that is reachable without Container Apps in front of it: there, the header can be forged.
"""

import os
from uuid import uuid4

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

VARIABLE = "ARCHMORPH_ALLOWED_USER_IDS"
HEADER = "x-ms-client-principal-id"


class AllowedUsers:
    """Without the variable everyone may use the server, which is right on your own computer."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        value = os.environ.get(VARIABLE)
        self.allowed = (
            None if value is None else {user.strip() for user in value.split(",") if user.strip()}
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.allowed is None or scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        users = Headers(scope=scope).getlist(HEADER)
        if scope["type"] == "http" and len(users) == 1 and users[0] in self.allowed:
            await self.app(scope, receive, send)
            return
        request_id = uuid4().hex
        response = JSONResponse(
            {
                "type": "about:blank",
                "title": "Forbidden",
                "status": 403,
                "detail": "This account may not use this Archmorph server.",
                "request_id": request_id,
            },
            status_code=403,
            headers={"X-Request-ID": request_id},
            media_type="application/problem+json",
        )
        await response(scope, receive, send)
