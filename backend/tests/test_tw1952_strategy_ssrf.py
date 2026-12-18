# Prepared by Twistor Holdings LLC
"""TW-1952 (Rex TW-1937 finding 7): strategy.py SSRF redirect hop.

RED-first contract: every redirect hop is revalidated with the flows-guard
pattern (backend/app/flows/executor.py _safe_webhook_host: all resolved
addresses must be public) before it is followed. A public URL that 302s to
a private/metadata address is refused and the internal target is never
requested. Redirects are capped; https->http downgrade is refused.
"""

from __future__ import annotations

import asyncio
import socket

import httpx
import pytest

from app.services import strategy

PUBLIC_IP = "93.184.216.34"
METADATA_IP = "169.254.169.254"

_DNS = {
    "public.example": [PUBLIC_IP],
    "www.public.example": [PUBLIC_IP],
    "internal.example": [METADATA_IP],
    "mixed.example": [PUBLIC_IP, "10.0.0.5"],
    "html.duckduckgo.com": [PUBLIC_IP],
}


@pytest.fixture(autouse=True)
def fake_dns(monkeypatch):
    def fake_getaddrinfo(host, port, *a, **k):
        ips = _DNS.get(host)
        if ips is None:
            raise socket.gaierror(f"unknown host {host}")
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port or 443)) for ip in ips
        ]

    monkeypatch.setattr(strategy.socket, "getaddrinfo", fake_getaddrinfo)
    monkeypatch.setattr(
        strategy.socket,
        "gethostbyname",
        lambda host: (_DNS.get(host) or ["127.0.0.1"])[0],
    )


def _run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------- URL validation
@pytest.mark.parametrize(
    "url",
    [
        "http://internal.example/latest/meta-data/",
        "https://mixed.example/",  # one private answer poisons the name
        "http://127.0.0.1/admin",
        "http://[::1]/admin",
        "file:///etc/passwd",
        "https://user:pass@public.example/",  # embedded credentials refused
        "https://unknown.example/",
    ],
)
def test_assert_safe_url_rejects(url):
    with pytest.raises(ValueError):
        strategy._assert_safe_url(url)


def test_assert_safe_url_accepts_public():
    strategy._assert_safe_url("https://public.example/pricing")


# ------------------------------------------------------- redirect hops
def _transport(handler):
    return httpx.MockTransport(handler)


def test_fetch_redirect_to_metadata_is_refused_and_never_requested():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.host == "public.example":
            return httpx.Response(
                302, headers={"Location": "http://internal.example/latest/meta-data/"}
            )
        return httpx.Response(200, text="<p>SECRET METADATA price $1</p>")

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/", transport=_transport(handler)
        )
    )
    assert "SECRET" not in text
    assert requested == ["https://public.example/"]


def test_fetch_scheme_relative_redirect_to_internal_is_refused():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.host == "public.example":
            return httpx.Response(
                302, headers={"Location": "//internal.example/latest/meta-data/"}
            )
        return httpx.Response(200, text="<p>SECRET price $1</p>")

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/", transport=_transport(handler)
        )
    )
    assert "SECRET" not in text
    assert requested == ["https://public.example/"]


def test_fetch_redirect_to_public_is_followed():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "public.example":
            return httpx.Response(
                301, headers={"Location": "https://www.public.example/pricing"}
            )
        return httpx.Response(
            200,
            text="<html><body><p>Our pricing plan costs $49 per month "
            "for the full service package today.</p></body></html>",
        )

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/", transport=_transport(handler)
        )
    )
    assert "$49" in text


def test_fetch_relative_redirect_is_followed():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/":
            return httpx.Response(302, headers={"Location": "/pricing"})
        return httpx.Response(
            200, text="<p>Service rate is $75 per hour for every plan.</p>"
        )

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/", transport=_transport(handler)
        )
    )
    assert "$75" in text


def test_fetch_https_downgrade_redirect_is_refused():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.scheme == "https":
            return httpx.Response(
                302, headers={"Location": "http://public.example/pricing"}
            )
        return httpx.Response(200, text="<p>DOWNGRADED price $1</p>")

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/", transport=_transport(handler)
        )
    )
    assert "DOWNGRADED" not in text
    assert requested == ["https://public.example/"]


def test_fetch_redirect_loop_is_capped():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://public.example/loop"})

    text = _run(
        strategy._fetch_page_text(
            "https://public.example/loop", transport=_transport(handler)
        )
    )
    assert "Could not fetch" in text or "Skipped" in text
    assert len(requested) <= 6  # initial + at most 5 hops


def test_ddg_redirect_to_internal_is_refused_and_never_requested():
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.host == "html.duckduckgo.com":
            return httpx.Response(302, headers={"Location": "http://internal.example/"})
        return httpx.Response(200, text="SECRET")

    results = _run(strategy._ddg_search("hvac denver", transport=_transport(handler)))
    assert results == []
    assert requested == ["https://html.duckduckgo.com/html/"]
