"""Polite HTTP GET for public sources: identifying User-Agent, robots.txt first, bounded size."""

import http.client
import ssl
import urllib.error
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import Message
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import certifi

from campus_safety import __version__

USER_AGENT = (
    f"campus-safety-signal/{__version__} (+https://github.com/Ashup1101/campus-safety-signal)"
)
TIMEOUT_SECONDS = 30
MAX_BYTES = 20 * 1024 * 1024
INTERMEDIATES = Path(__file__).with_name("intermediates.pem")


class FetchError(RuntimeError):
    """The request failed, or returned something we refuse to use."""


class HTTPStatusError(FetchError):
    def __init__(self, url: str, status: int) -> None:
        super().__init__(f"GET {url} returned HTTP {status}")
        self.status = status


class RobotsDisallowedError(FetchError):
    """robots.txt forbids the URL, or could not be read, which we treat the same."""


@dataclass(frozen=True)
class Page:
    url: str
    body: bytes
    fetched_at: datetime
    status: int = 200  # 304: unchanged since the etag / last_modified sent; body is empty
    etag: str | None = None
    last_modified: str | None = None


def decode_body(raw: bytes, content_encoding: str, max_bytes: int = MAX_BYTES) -> bytes:
    encoding = content_encoding.strip().lower()
    if encoding in ("", "identity"):
        return raw
    if encoding != "gzip":
        raise FetchError(f"unsupported Content-Encoding {content_encoding!r}")
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)  # 16+ expects a gzip header
    try:
        # Cap the output so a small compressed body can't inflate without limit.
        body = inflater.decompress(raw, max_bytes + 1)
    except zlib.error as e:
        raise FetchError(f"corrupt gzip body: {e}") from e
    if len(body) > max_bytes:
        raise FetchError(f"body exceeds {max_bytes} bytes once decompressed")
    if not inflater.eof:
        raise FetchError("truncated gzip body")
    return body


def get(url: str, max_bytes: int = MAX_BYTES) -> bytes:
    return _get(url, max_bytes, TIMEOUT_SECONDS)[1]


@cache
def tls_context() -> ssl.SSLContext:
    """System roots, Mozilla's current roots (certifi), and intermediates some servers fail to
    send. Chains must still end at a self-signed trusted root: partial chains (an intermediate
    as trust anchor) stay disabled. certifi matters where the system store is older or trimmed,
    as in AWS Lambda, which lacks the emSign root behind emergency.iu.edu."""
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    context.load_verify_locations(cadata=INTERMEDIATES.read_text())
    context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    return context


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Requests that carry credentials never follow redirects (urllib would forward the
    credential header to whatever host the redirect names)."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def _get(
    url: str,
    max_bytes: int,
    timeout: float,
    extra: dict[str, str] | None = None,
    follow_redirects: bool = True,
) -> tuple[int, bytes, Message]:
    if urlsplit(url).scheme != "https":
        raise FetchError(f"refusing non-https URL {url!r}")
    # https is enforced above, so no file:// or other handlers are reachable.
    headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip", **(extra or {})}
    request = urllib.request.Request(url, headers=headers)  # noqa: S310
    try:
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=tls_context()),
            *(() if follow_redirects else (_NoRedirect,)),
        )
        with opener.open(request, timeout=timeout) as response:
            if urlsplit(response.geturl()).scheme != "https":
                raise FetchError(f"{url} redirected off https to {response.geturl()}")
            raw = response.read(max_bytes + 1)
            encoding = response.headers.get("Content-Encoding", "")
            status, received = response.status, response.headers
    except urllib.error.HTTPError as e:
        if e.code == 304 and extra:
            return 304, b"", e.headers
        raise HTTPStatusError(url, e.code) from e
    except (OSError, http.client.HTTPException) as e:
        raise FetchError(f"GET {url} failed: {e}") from e
    if len(raw) > max_bytes:
        raise FetchError(f"GET {url} body exceeds {max_bytes} bytes")
    return status, decode_body(raw, encoding, max_bytes), received


def robots_allows(robots_txt: str, url: str) -> bool:
    rules = urllib.robotparser.RobotFileParser()
    rules.parse(robots_txt.splitlines())
    return rules.can_fetch(USER_AGENT, url)


@cache
def _robots_txt(robots_url: str) -> str | None:
    """robots.txt for a host, once per process; None means none exists (everything allowed)."""
    try:
        return get(robots_url).decode("utf-8", errors="replace")
    except HTTPStatusError as e:
        # RFC 9309: a missing robots.txt allows everything. Like CPython's robotparser, treat
        # 401/403 as a ban; 5xx means unreachable, which also bans.
        if 400 <= e.status < 500 and e.status not in (401, 403):
            return None
        raise RobotsDisallowedError(f"{robots_url} returned HTTP {e.status}") from e


def check_robots(url: str) -> None:
    parts = urlsplit(url)
    robots_txt = _robots_txt(urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", "")))
    if robots_txt is not None and not robots_allows(robots_txt, url):
        raise RobotsDisallowedError(f"robots.txt disallows {url}")


def polite_get(
    url: str,
    max_bytes: int = MAX_BYTES,
    timeout: float = TIMEOUT_SECONDS,
    etag: str | None = None,
    last_modified: str | None = None,
    headers: dict[str, str] | None = None,
) -> Page:
    """GET after a robots.txt check. With etag / last_modified it is a conditional request and
    an unchanged page comes back as status 304 with an empty body. Extra headers (a vendor's
    credential) are never sent across a redirect: the request does not follow one."""
    check_robots(url)
    conditional = {"If-None-Match": etag} if etag else {}
    if last_modified:
        conditional["If-Modified-Since"] = last_modified
    if headers:
        extra = {**conditional, **headers}
        status, body, received = _get(url, max_bytes, timeout, extra, follow_redirects=False)
    else:
        status, body, received = _get(url, max_bytes, timeout, conditional)
    return Page(
        url=url,
        body=body,
        fetched_at=datetime.now(UTC),
        status=status,
        etag=received.get("ETag") or etag,
        last_modified=received.get("Last-Modified") or last_modified,
    )
