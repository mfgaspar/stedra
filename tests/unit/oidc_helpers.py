"""A fake Dex: signs tokens with a key generated in the test, publishes its JWKS."""

from __future__ import annotations

import json
import time
from collections.abc import Sequence
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "https://dex.test"


class FakeIssuer:
    issuer = ISSUER

    def __init__(self, kid: str = "test-key") -> None:
        self.kid = kid
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key()))
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [jwk]}

    def token(
        self,
        sub: str = "alice",
        *,
        email: str | None = "alice@example.com",
        email_verified: bool | None = True,
        name: str | None = "Alice",
        groups: Sequence[str] = (),
        aud: str = "stedra-desktop",
        exp_in: int = 300,
        issuer: str | None = None,
        kid: str | None = None,
        groups_claim: str = "groups",
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": issuer or self.issuer,
            "sub": sub,
            "aud": aud,
            "iat": now,
            "exp": now + exp_in,
            groups_claim: list(groups),
        }
        if email is not None:
            claims["email"] = email
        if email_verified is not None:
            claims["email_verified"] = email_verified
        if name is not None:
            claims["name"] = name
        return jwt.encode(claims, self._key, algorithm="RS256", headers={"kid": kid or self.kid})
