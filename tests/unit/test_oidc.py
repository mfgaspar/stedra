from __future__ import annotations

import base64
import json
from typing import Any

import pytest

from stedra.access.oidc import OidcError, TokenVerifier
from tests.unit.oidc_helpers import FakeIssuer


def _verifier(issuer: FakeIssuer, **kw: Any) -> TokenVerifier:
    return TokenVerifier(issuer.issuer, ["stedra-desktop"], jwks=issuer.jwks, **kw)


def test_valid_token_gives_claims() -> None:
    fake = FakeIssuer()
    claims = _verifier(fake).verify(fake.token("alice", groups=["eng", "ops"]))
    assert claims.issuer == "https://dex.test"
    assert claims.sub == "alice"
    assert claims.email == "alice@example.com"
    assert claims.name == "Alice"
    assert claims.groups == ("eng", "ops")


def test_email_verified_only_when_the_token_says_so() -> None:
    fake = FakeIssuer()
    v = _verifier(fake)
    assert v.verify(fake.token()).email_verified is True
    assert v.verify(fake.token(email_verified=False)).email_verified is False
    assert v.verify(fake.token(email_verified=None)).email_verified is False  # absent


def test_name_falls_back_to_email_then_sub() -> None:
    fake = FakeIssuer()
    v = _verifier(fake)
    assert v.verify(fake.token(name=None)).name == "alice@example.com"
    assert v.verify(fake.token(name=None, email=None)).name == "alice"


def test_expired_token_refused() -> None:
    fake = FakeIssuer()
    with pytest.raises(OidcError):
        _verifier(fake).verify(fake.token(exp_in=-3600))


def test_wrong_audience_refused() -> None:
    fake = FakeIssuer()
    with pytest.raises(OidcError):
        _verifier(fake).verify(fake.token(aud="someone-else"))


def test_wrong_issuer_refused() -> None:
    fake = FakeIssuer()
    with pytest.raises(OidcError):
        _verifier(fake).verify(fake.token(issuer="https://evil.test"))


def test_bad_signature_refused() -> None:
    fake, other = FakeIssuer(), FakeIssuer()
    with pytest.raises(OidcError):
        _verifier(fake).verify(other.token())


def test_unknown_kid_refetches_once() -> None:
    fake = FakeIssuer()
    calls: list[int] = []

    def jwks() -> dict[str, Any]:
        calls.append(1)
        return fake.jwks()

    v = TokenVerifier(fake.issuer, ["stedra-desktop"], jwks=jwks)
    with pytest.raises(OidcError):
        v.verify(fake.token(kid="rotated"))
    assert len(calls) == 2


class _Keys:
    """A JWKS source that counts its fetches, and a clock the test moves."""

    def __init__(self, fake: FakeIssuer) -> None:
        self.fake = fake
        self.fetches = 0
        self.now = 1000.0

    def jwks(self) -> dict[str, Any]:
        self.fetches += 1
        return self.fake.jwks()

    def verifier(self) -> TokenVerifier:
        return TokenVerifier(
            self.fake.issuer, ["stedra-desktop"], jwks=self.jwks, clock=lambda: self.now
        )


def test_unknown_kids_refetch_at_most_once_a_minute() -> None:
    keys = _Keys(FakeIssuer())
    v = keys.verifier()
    for kid in ("junk-1", "junk-2", "junk-3"):
        with pytest.raises(OidcError, match="no signing key"):
            v.verify(keys.fake.token(kid=kid))
    assert keys.fetches == 2  # the first load, then one refetch for the unknown kids
    v.verify(keys.fake.token())  # known kids still verify meanwhile
    keys.now += 61
    with pytest.raises(OidcError):
        v.verify(keys.fake.token(kid="junk-4"))
    assert keys.fetches == 3


def test_rotated_key_is_picked_up() -> None:
    keys = _Keys(FakeIssuer(kid="old"))
    v = keys.verifier()
    assert v.verify(keys.fake.token()).sub == "alice"
    keys.fake = FakeIssuer(kid="new")  # the issuer rotates its key
    assert v.verify(keys.fake.token()).sub == "alice"
    assert keys.fetches == 2


def test_concurrent_unknown_kids_refetch_once() -> None:
    import threading

    keys = _Keys(FakeIssuer())
    v = keys.verifier()
    v.verify(keys.fake.token())
    tokens = [keys.fake.token(kid=f"junk-{i}") for i in range(8)]

    refused: list[str] = []

    def attempt(token: str) -> None:
        try:
            v.verify(token)
        except OidcError:
            refused.append(token)

    threads = [threading.Thread(target=attempt, args=(t,)) for t in tokens]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(refused) == len(tokens)
    assert keys.fetches == 2


def test_groups_claim_name_configurable() -> None:
    fake = FakeIssuer()
    token = fake.token(groups=["admins"], groups_claim="roles")
    claims = _verifier(fake, groups_claim="roles").verify(token)
    assert claims.groups == ("admins",)
    assert _verifier(fake).verify(token).groups == ()


def test_none_algorithm_refused() -> None:
    fake = FakeIssuer()

    def b64(obj: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    token = (
        b64({"alg": "none", "typ": "JWT", "kid": fake.kid})
        + "."
        + b64(
            {
                "iss": fake.issuer,
                "sub": "alice",
                "aud": "stedra-desktop",
                "iat": 1,
                "exp": 9999999999,
            }
        )
        + "."
    )
    with pytest.raises(OidcError):
        _verifier(fake).verify(token)


def test_garbage_token_refused() -> None:
    with pytest.raises(OidcError):
        _verifier(FakeIssuer()).verify("not-a-jwt")
