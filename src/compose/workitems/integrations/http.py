"""Bounded, redirect-free HTTP for project-owned backlog integrations."""

from __future__ import annotations

import ipaddress
import json
import socket
import zlib
from typing import Any
from urllib.parse import urlsplit

import httpx

from compose.workitems.integrations.config import (
    IntegrationError,
    IntegrationKind,
    local_loopback_http_enabled,
)

MAX_RESPONSE_BYTES = 5 * 1024 * 1024
RESPONSE_CHUNK_BYTES = 64 * 1024
MAX_ITEMS = 500
REQUEST_TIMEOUT_SECONDS = 10
_ALLOWED_CLOUD_HOSTS: dict[str, tuple[str, ...]] = {
    "jira": (".atlassian.net",),
    "azure_devops": ("dev.azure.com", ".visualstudio.com"),
    "github": ("api.github.com",),
}


class UpstreamError(IntegrationError):
    """An upstream response failed without exposing its body or credentials."""


def request_json(
    method: str,
    url: str,
    *,
    kind: IntegrationKind,
    headers: dict[str, str],
    json_body: Any = None,
) -> tuple[Any, httpx.Headers]:
    """Make one bounded JSON request; redirects and upstream bodies never escape."""
    try:
        request_headers = {"Accept-Encoding": "gzip, deflate"}
        request_headers.update(headers)
        with (
            _client(url, kind) as client,
            client.stream(method, url, headers=request_headers, json=json_body) as response,
        ):
            response.raise_for_status()
            body = _read_bounded_body(response, kind)
            if not body:
                return None, response.headers
            try:
                return json.loads(body), response.headers
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise UpstreamError(f"{kind} returned invalid JSON") from None
    except UpstreamError:
        raise
    except httpx.HTTPStatusError as exc:
        raise UpstreamError(f"{kind} returned HTTP {exc.response.status_code}") from None
    except httpx.HTTPError as exc:
        raise UpstreamError(f"{kind} request failed ({type(exc).__name__})") from None
    except OSError as exc:
        raise UpstreamError(f"{kind} request failed ({type(exc).__name__})") from None


def _read_bounded_body(response: httpx.Response, kind: IntegrationKind) -> bytearray:
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    if encoding in {"", "identity"}:
        decoder = None
    elif encoding == "gzip":
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    elif encoding == "deflate":
        decoder = zlib.decompressobj()
    else:
        raise UpstreamError(f"{kind} returned an unsupported content encoding")

    body = bytearray()
    raw_size = 0
    try:
        for raw_chunk in response.iter_raw(chunk_size=RESPONSE_CHUNK_BYTES):
            raw_size += len(raw_chunk)
            if raw_size > MAX_RESPONSE_BYTES:
                raise UpstreamError(
                    f"{kind} response exceeds {MAX_RESPONSE_BYTES} bytes"
                )
            if decoder is None:
                _append_bounded(body, raw_chunk, kind)
                continue

            pending = raw_chunk
            while pending:
                decoded = decoder.decompress(
                    pending, MAX_RESPONSE_BYTES + 1 - len(body)
                )
                remaining = pending
                pending = decoder.unconsumed_tail
                _append_bounded(body, decoded, kind)
                if decoder.unused_data or (pending == remaining and not decoded):
                    raise UpstreamError(f"{kind} returned an invalid compressed response")
        if decoder is not None and not decoder.eof:
            raise UpstreamError(f"{kind} returned an invalid compressed response")
    except zlib.error:
        raise UpstreamError(f"{kind} returned an invalid compressed response") from None
    return body


def _append_bounded(body: bytearray, chunk: bytes, kind: IntegrationKind) -> None:
    if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
        raise UpstreamError(f"{kind} response exceeds {MAX_RESPONSE_BYTES} bytes")
    body.extend(chunk)


def check_item_count(kind: IntegrationKind, count: int) -> None:
    if count > MAX_ITEMS:
        raise UpstreamError(f"{kind} returned more than {MAX_ITEMS} items")


def _client(url: str, kind: IntegrationKind) -> httpx.Client:
    parsed = _validate_url(url, kind)
    host = parsed.hostname
    assert host is not None
    local_loopback = kind == "webhook" and local_loopback_http_enabled(parsed)
    port = parsed.port or (80 if local_loopback else 443)
    if local_loopback:
        addresses = _resolve_public_addresses(host, port, allow_loopback=True)
    else:
        addresses = _resolve_public_addresses(host, port)

    transport = httpx.HTTPTransport(trust_env=False, retries=0)
    pool: Any = transport._pool
    pool._network_backend = _PinnedNetworkBackend(
        pool._network_backend, host.lower().rstrip("."), addresses[0]
    )
    return httpx.Client(
        transport=transport,
        timeout=REQUEST_TIMEOUT_SECONDS,
        follow_redirects=False,
        trust_env=False,
    )


def _validate_url(url: str, kind: IntegrationKind) -> Any:
    parsed = urlsplit(url)
    try:
        host = (parsed.hostname or "").lower().rstrip(".")
        local_loopback = kind == "webhook" and local_loopback_http_enabled(parsed)
        valid = (
            (parsed.scheme.lower() == "https" or local_loopback)
            and bool(host)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
            and "#" not in url
            and (parsed.port in {None, 443} or local_loopback)
        )
    except ValueError:
        valid = False
        host = ""
    if not valid:
        raise IntegrationError("Integration URL must use HTTPS without credentials or fragments")
    if kind != "webhook" and not any(
        host == suffix.lstrip(".") if not suffix.startswith(".") else host.endswith(suffix)
        for suffix in _ALLOWED_CLOUD_HOSTS[kind]
    ):
        raise IntegrationError(f"Invalid {kind} service host")
    return parsed


def _resolve_public_addresses(
    host: str, port: int, *, allow_loopback: bool = False
) -> tuple[str, ...]:
    """Resolve once and reject any non-public answer before connecting."""
    expected_loopback: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    if allow_loopback:
        try:
            expected_loopback = ipaddress.ip_address(host)
        except ValueError:
            raise IntegrationError("Local webhook URLs must use a loopback IP address") from None
        if not expected_loopback.is_loopback:
            raise IntegrationError("Local webhook URLs must use a loopback IP address")

    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise IntegrationError("Integration hostname could not be resolved") from None
    addresses: list[str] = []
    for record in records:
        raw_address = record[4][0]
        if not isinstance(raw_address, str):
            raise IntegrationError("Integration hostname resolved to an invalid address")
        address = raw_address.split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            raise IntegrationError("Integration hostname resolved to an invalid address") from None
        if allow_loopback:
            if ip != expected_loopback or not ip.is_loopback:
                raise IntegrationError("Integration hostname resolved to an unsafe destination")
        elif (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
        ):
            raise IntegrationError("Integration hostname resolved to an unsafe destination")
        if address not in addresses:
            addresses.append(address)
    if not addresses:
        raise IntegrationError("Integration hostname has no addresses")
    return tuple(addresses)


class _PinnedNetworkBackend:
    """Replace the socket destination while retaining the URL hostname for TLS SNI."""

    def __init__(self, backend: Any, hostname: str, address: str) -> None:
        self._backend = backend
        self._hostname = hostname
        self._address = address

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> Any:
        if host.lower().rstrip(".") != self._hostname:
            raise OSError("Unexpected outbound host")
        return self._backend.connect_tcp(
            self._address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    def connect_unix_socket(self, path: str, timeout: float | None = None) -> Any:
        return self._backend.connect_unix_socket(path, timeout=timeout)


def _next_link(headers: httpx.Headers) -> str | None:
    link = headers.get("Link", "")
    for segment in link.split(","):
        if 'rel="next"' not in segment and "rel=next" not in segment:
            continue
        opening, closing = segment.find("<"), segment.find(">")
        if opening >= 0 and closing > opening:
            return str(segment[opening + 1 : closing])
    return None
