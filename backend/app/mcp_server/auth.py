from __future__ import annotations

import json
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Callable

from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from sqlalchemy.orm import Session

from app.core.security import decode_access_token
from app.database.session import SessionLocal
from app.models.identity import User


@dataclass(frozen=True)
class MCPPrincipal:
    user_id: str
    is_evaluation_user: bool


current_principal: ContextVar[MCPPrincipal | None] = ContextVar("twiggy_mcp_principal", default=None)
session_factory: Callable[[], Session] = SessionLocal


def get_mcp_principal() -> MCPPrincipal:
    principal = current_principal.get()
    if principal is None:
        raise RuntimeError("MCP request has no authenticated principal")
    return principal


class BearerAuthMiddleware:
    """ASGI auth boundary around MCP only; every MCP HTTP exchange is re-authenticated."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        headers = [(key.lower(), value) for key, value in scope.get("headers", [])]
        credentials = [value for key, value in headers if key == b"authorization"]
        authorization = credentials[0].decode("latin-1") if len(credentials) == 1 else ""
        scheme, _, token = authorization.partition(" ")
        payload = decode_access_token(token.strip()) if scheme.lower() == "bearer" and token.strip() else None
        principal: MCPPrincipal | None = None
        if payload is not None:
            with session_factory() as db:
                user = db.get(User, payload["sub"])
                if user is not None and user.is_evaluation_user == payload["eval"]:
                    principal = MCPPrincipal(user_id=user.id, is_evaluation_user=user.is_evaluation_user)
        if principal is None:
            body = json.dumps({"error": "invalid_or_expired_bearer_token"}).encode("utf-8")
            await send({
                "type": "http.response.start", "status": 401,
                "headers": [(b"content-type", b"application/json"), (b"www-authenticate", b"Bearer")],
            })
            await send({"type": "http.response.body", "body": body})
            return
        # SDK 1.30 binds stateful transports to scope["user"] (client, issuer,
        # subject). A ContextVar alone authenticates tools but leaves sessions
        # ownerless. Supply identity only, never the bearer credential itself.
        sdk_user = AuthenticatedUser(AccessToken(
            token="", client_id="twiggy-genie", subject=principal.user_id, scopes=[],
        ))
        context_token = current_principal.set(principal)
        try:
            await self.app({**scope, "user": sdk_user}, receive, send)
        finally:
            current_principal.reset(context_token)
