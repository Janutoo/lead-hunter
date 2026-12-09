"""SSRF-safe HTTP fetcher for checking third-party business websites.

Guarantees:
- only http/https on ports 80/443, no userinfo, hostnames must be public DNS names;
- every resolved address must be globally routable (blocks private, loopback, link-local
  incl. 169.254.169.254, CGNAT, multicast, reserved, IPv6 ULA, IPv4-mapped IPv6 tricks);
- the TCP connection is made to the *validated IP* (no DNS-rebinding window), while TLS SNI
  and certificate validation still use the hostname;
- redirects are followed manually, each hop re-validated;
- strict timeouts, body size cap, global and per-host concurrency limits, no cookies/proxies.
"""

import asyncio
import codecs
import ipaddress
import re
import socket
import ssl
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import certifi
import httpcore

_BLOCKED_HOSTNAMES = {
    "localhost",
    "metadata",
    "metadata.google.internal",
    "metadata.goog",
    "instance-data",
    "instance-data.ec2.internal",
}
_ALLOWED_PORTS = {80, 443}
_REDIRECT_CODES = {301, 302, 303, 307, 308}
# Dedicated resolver threads so DNS lookups never queue behind other blocking work.
_DNS_EXECUTOR = ThreadPoolExecutor(max_workers=32, thread_name_prefix="dns")


class UnsafeTargetError(Exception):
    pass


class DnsFailureError(Exception):
    pass


@dataclass
class FetchResult:
    url: str
    final_url: str | None = None
    status: int | None = None
    content_type: str | None = None
    text: str | None = None
    error: str | None = None  # unsafe | dns_error | connect_error | tls_error | timeout | ...
    redirects: list[str] = field(default_factory=list)
    truncated: bool = False


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(ip.ipv4_mapped)
        if ip.sixtofour is not None or ip.teredo is not None:
            return False
    return bool(
        ip.is_global
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_private
    )


def validate_url(url: str) -> tuple[str, int]:
    """Validate scheme/host/port. Returns (host, port). Raises UnsafeTargetError."""
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise UnsafeTargetError(f"niedozwolony schemat: {scheme or '-'}")
    if parts.username or parts.password:
        raise UnsafeTargetError("URL z danymi logowania")
    host = (parts.hostname or "").rstrip(".").lower()
    if not host:
        raise UnsafeTargetError("brak hosta")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as e:
        raise UnsafeTargetError("niepoprawny port") from e
    if port not in _ALLOWED_PORTS:
        raise UnsafeTargetError(f"niedozwolony port {port}")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not is_public_ip(ip):
            raise UnsafeTargetError(f"adres niepubliczny {ip}")
        return host, port
    if host in _BLOCKED_HOSTNAMES or "." not in host:
        raise UnsafeTargetError(f"niedozwolony host {host}")
    if host.endswith((".local", ".internal", ".localhost", ".lan", ".home.arpa")):
        raise UnsafeTargetError(f"niedozwolony host {host}")
    return host, port


async def resolve_public(host: str, port: int, timeout: float = 4.0) -> list[str]:
    """Resolve and require that EVERY address is public. Returns IPs as strings."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if not is_public_ip(ip):
            raise UnsafeTargetError(f"adres niepubliczny {ip}")
        return [str(ip)]
    loop = asyncio.get_running_loop()
    try:
        infos = await asyncio.wait_for(
            loop.run_in_executor(
                _DNS_EXECUTOR,
                lambda: socket.getaddrinfo(host, port, type=socket.SOCK_STREAM),
            ),
            timeout=timeout,
        )
    except (socket.gaierror, TimeoutError, UnicodeError) as e:
        raise DnsFailureError(f"DNS: {host}") from e
    addrs: list[str] = []
    for family, _, _, _, sockaddr in infos:
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        addr = sockaddr[0].split("%")[0]
        parsed = ipaddress.ip_address(addr)
        if not is_public_ip(parsed):
            raise UnsafeTargetError(f"{host} wskazuje na adres niepubliczny {parsed}")
        if addr not in addrs:
            addrs.append(addr)
    if not addrs:
        raise DnsFailureError(f"DNS: brak adresów dla {host}")
    # Prefer IPv4 (more broadly reachable from small VPSes).
    return sorted(addrs, key=lambda a: ":" in a)


class GuardedBackend(httpcore.AsyncNetworkBackend):
    """Resolves + validates the host itself and connects to the validated IP."""

    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if isinstance(host, bytes):
            host = host.decode("ascii")
        ips = await resolve_public(host, port)
        last: Exception | None = None
        for ip in ips[:3]:
            try:
                return await self._inner.connect_tcp(
                    ip,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError) as e:
                last = e
        assert last is not None
        raise last

    async def connect_unix_socket(self, path, timeout=None, socket_options=None):  # noqa: ARG002
        raise UnsafeTargetError("gniazda unix są zablokowane")

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


_CHARSET_RE = re.compile(rb"charset\s*=\s*[\"']?([A-Za-z0-9_\-:.]+)", re.I)


def _charset(content_type: str | None, body: bytes) -> str:
    candidates: list[str] = []
    if content_type:
        m = _CHARSET_RE.search(content_type.encode("latin-1", "ignore"))
        if m:
            candidates.append(m.group(1).decode("ascii", "ignore"))
    m = _CHARSET_RE.search(body[:4096])
    if m:
        candidates.append(m.group(1).decode("ascii", "ignore"))
    for cs in candidates:
        try:
            codecs.lookup(cs)
            return cs
        except LookupError:
            continue
    return "utf-8"


class SafeFetcher:
    def __init__(
        self,
        user_agent: str,
        timeout_s: float = 8.0,
        max_bytes: int = 1_000_000,
        concurrency: int = 8,
        per_host: int = 2,
    ):
        ctx = ssl.create_default_context(cafile=certifi.where())
        self.pool = httpcore.AsyncConnectionPool(
            ssl_context=ctx,
            network_backend=GuardedBackend(),
            max_connections=max(64, concurrency * 4),
            retries=0,
        )
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.max_bytes = max_bytes
        self._sem = asyncio.Semaphore(concurrency)
        self._host_sems: dict[str, asyncio.Semaphore] = defaultdict(
            lambda: asyncio.Semaphore(per_host)
        )

    async def aclose(self) -> None:
        await self.pool.aclose()

    async def _one(
        self, url: str, timeout_s: float | None = None, user_agent: str | None = None
    ) -> tuple[int, dict[str, str], bytes, bool]:
        host, _ = validate_url(url)
        headers = [
            (b"User-Agent", (user_agent or self.user_agent).encode()),
            (b"Accept", b"text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"),
            (b"Accept-Language", b"pl,en;q=0.8,sq;q=0.6,it;q=0.5"),
            (b"Accept-Encoding", b"identity"),
        ]
        async with self._sem, self._host_sems[host]:
            async with asyncio.timeout(timeout_s or self.timeout_s):
                async with self.pool.stream(
                    "GET",
                    url,
                    headers=headers,
                    extensions={
                        # The read timeout follows the request budget, so a patient retry of a
                        # slow, uncached page (wildwest.al: 8 s) can actually finish.
                        "timeout": {
                            "connect": 4.0,
                            "read": max(6.0, (timeout_s or self.timeout_s) - 1.0),
                            "write": 4.0,
                            "pool": 6.0,
                        }
                    },
                ) as resp:
                    hdrs = {
                        k.decode("latin-1").lower(): v.decode("latin-1") for k, v in resp.headers
                    }
                    ctype = hdrs.get("content-type", "")
                    body = b""
                    truncated = False
                    if resp.status not in _REDIRECT_CODES and (
                        not ctype or "html" in ctype or "text" in ctype
                    ):
                        async for chunk in resp.aiter_stream():
                            body += chunk
                            if len(body) >= self.max_bytes:
                                body = body[: self.max_bytes]
                                truncated = True
                                break
                    return resp.status, hdrs, body, truncated

    async def fetch(
        self,
        url: str,
        max_redirects: int = 5,
        timeout_s: float | None = None,
        user_agent: str | None = None,
    ) -> FetchResult:
        result = FetchResult(url=url)
        current = url
        for _ in range(max_redirects + 1):
            try:
                status, hdrs, body, truncated = await self._one(current, timeout_s, user_agent)
            except UnsafeTargetError as e:
                result.error = "unsafe"
                result.text = str(e)
                return result
            except DnsFailureError:
                result.error = "dns_error"
                return result
            except TimeoutError:
                result.error = "timeout"
                return result
            except httpcore.ConnectTimeout:
                result.error = "timeout"
                return result
            except httpcore.ConnectError as e:
                cause = e.__context__ or e.__cause__
                result.error = (
                    "tls_error"
                    if isinstance(cause, ssl.SSLError) or "SSL" in str(e)
                    else "connect_error"
                )
                return result
            except (httpcore.ReadTimeout, httpcore.WriteTimeout, httpcore.PoolTimeout):
                result.error = "timeout"
                return result
            except (httpcore.ProtocolError, httpcore.NetworkError, httpcore.UnsupportedProtocol):
                result.error = "protocol_error"
                return result
            except ssl.SSLError:
                result.error = "tls_error"
                return result
            except OSError:
                result.error = "connect_error"
                return result

            if status in _REDIRECT_CODES and hdrs.get("location"):
                nxt = urljoin(current, hdrs["location"].strip())
                result.redirects.append(nxt)
                current = nxt
                continue
            result.final_url = current
            result.status = status
            result.content_type = hdrs.get("content-type")
            result.truncated = truncated
            if body:
                result.text = body.decode(_charset(result.content_type, body), errors="replace")
            return result
        result.error = "too_many_redirects"
        return result
