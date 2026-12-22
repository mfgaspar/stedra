"""What the routes depend on: the server, and who is asking. (No postponed annotations:
FastAPI reads them.)"""

import secrets
from datetime import UTC
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Header, HTTPException, Request

from stedra.access import audit, members
from stedra.access.models import User
from stedra.access.oidc import Claims, OidcError
from stedra.access.principal import LOCAL, SERVICE, Principal
from stedra.core import store
from stedra.core.db import utcnow

if TYPE_CHECKING:
    from stedra.api.app import Server

SIGN_IN_REQUIRED = "sign in required"


def get_server(request: Request) -> "Server":
    server: Server = request.app.state.server
    return server


S = Annotated["Server", Depends(get_server)]


def _bearer(authorization: str | None) -> str | None:
    scheme, _, given = (authorization or "").partition(" ")
    return given.strip() or None if scheme.lower() == "bearer" else None


def current_principal(
    server: S, authorization: Annotated[str | None, Header()] = None
) -> Principal:
    """Who is asking: the shared token's service, a person signed in through the issuer,
    or (with no issuer configured) whoever reaches the port, as before sign-in existed."""
    given = _bearer(authorization)
    token = server.config.server.token
    if token and given is not None and secrets.compare_digest(given, token):
        return SERVICE
    if server.verifier is not None:
        if given is None:
            raise HTTPException(401, SIGN_IN_REQUIRED)
        try:
            claims = server.verifier.verify(given)
        except OidcError as exc:
            raise HTTPException(401, f"invalid token: {exc}") from exc
        return _signed_in(server, claims)
    if token:
        raise HTTPException(401, "missing or wrong bearer token")
    return LOCAL


def _signed_in(server: "Server", claims: Claims) -> Principal:
    """Record the person's visit (an audit row on their first sign-in and each new UTC day)."""
    db = server.db
    before = store.get(db, User, f"{claims.issuer}|{claims.sub}")
    user = members.upsert_user(
        db, issuer=claims.issuer, sub=claims.sub, email=claims.email, name=claims.name,
        email_verified=claims.email_verified,
    )  # fmt: skip
    is_admin = bool(set(claims.groups) & set(server.config.auth.admin_groups))
    seen = before.last_seen if before is not None else None
    if seen is None or seen.astimezone(UTC).date() < utcnow().date():
        audit.record(
            db, actor_id=user.id, actor_name=user.name, action="sign_in",
            detail={"admin": is_admin},
        )  # fmt: skip
    return Principal(user.id, user.name, user.email, is_admin, "person")


P = Annotated[Principal, Depends(current_principal)]


def speaker(p: Principal, given: str | None) -> str | None:
    """Who said it: a signed-in person's own name (whatever the body says), else ``given``."""
    return p.name if p.kind == "person" else given
