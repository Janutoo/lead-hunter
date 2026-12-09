import ipaddress

import pytest

from app.verification.safe_fetch import (
    DnsFailureError,
    SafeFetcher,
    UnsafeTargetError,
    is_public_ip,
    resolve_public,
    validate_url,
)


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://127.0.0.1/",
        "http://10.0.0.5/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://metadata.google.internal/",
        "http://intranet/",
        "http://printer.local/",
        "ftp://example.com/",
        "file:///etc/passwd",
        "http://user:pass@example.com/",
        "http://example.com:8080/",
        "http://example.com:22/",
    ],
)
def test_validate_url_rejects(url):
    with pytest.raises(UnsafeTargetError):
        validate_url(url)


def test_validate_url_accepts_public():
    assert validate_url("https://example.com/menu") == ("example.com", 443)
    assert validate_url("http://8.8.8.8/") == ("8.8.8.8", 80)


@pytest.mark.parametrize(
    "ip,public",
    [
        ("8.8.8.8", True),
        ("1.1.1.1", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("169.254.169.254", False),
        ("100.64.1.1", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fd00::1", False),
        ("fe80::1", False),
        ("::ffff:10.0.0.1", False),
        ("2001:4860:4860::8888", True),
    ],
)
def test_is_public_ip(ip, public):
    assert is_public_ip(ipaddress.ip_address(ip)) is public


async def test_resolve_rejects_decimal_and_short_forms():
    # Alternative encodings resolve to loopback and must be refused after resolution.
    for host in ("2130706433", "127.1", "0x7f000001"):
        with pytest.raises((UnsafeTargetError, DnsFailureError)):
            await resolve_public(host, 80)


async def test_resolve_rejects_mixed_public_private(monkeypatch):
    import socket

    def fake_getaddrinfo(host, port, type=0):  # noqa: A002
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.215.14", port)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.7", port)),
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(UnsafeTargetError):
        await resolve_public("evil.example", 80)


async def test_fetcher_blocks_private_target_and_redirect(monkeypatch):
    f = SafeFetcher("test-agent")
    try:
        res = await f.fetch("http://127.0.0.1/")
        assert res.error == "unsafe"
        res = await f.fetch("http://169.254.169.254/latest/meta-data/")
        assert res.error == "unsafe"

        # A public page that redirects to an internal address must stop at the redirect hop.
        calls = []

        async def fake_one(url, timeout_s=None, user_agent=None):
            calls.append(url)
            if url.startswith("https://public.example"):
                return 302, {"location": "http://10.0.0.1/admin"}, b"", False
            validate_url(url)  # second hop -> raises UnsafeTargetError
            return 200, {}, b"secret", False

        monkeypatch.setattr(f, "_one", fake_one)
        res = await f.fetch("https://public.example/")
        assert res.error == "unsafe"
        assert res.text is None or "secret" not in res.text
    finally:
        await f.aclose()
