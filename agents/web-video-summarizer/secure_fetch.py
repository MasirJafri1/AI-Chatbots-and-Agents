"""Secure website loading for the web and video summarizer.

Standard library only. Every URL, including each redirect target, is
validated before any request is made:

* only ``http`` and ``https`` schemes, with no embedded credentials
* the hostname must resolve, and every resolved address must be a public
  unicast address (private, loopback, link local, multicast, reserved and
  unspecified addresses are rejected, which blocks SSRF targets such as
  cloud metadata endpoints)
* TLS certificates are verified with the default SSL context
* requests time out, downloads are size capped, and only textual content
  types are accepted

Errors raised to callers carry safe, generic messages. Internal details
such as resolved addresses are never included.
"""

from __future__ import annotations

import ipaddress
import socket
import ssl
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    Request,
    build_opener,
)

MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 5
ALLOWED_CONTENT_TYPES = {
    "text/html",
    "text/plain",
    "application/xhtml+xml",
}
_BLOCKED_HOSTNAMES = {"localhost"}


class UnsafeURLError(ValueError):
    """The URL is not safe to fetch."""


class WebsiteFetchError(RuntimeError):
    """The website could not be loaded safely."""


def _default_resolver(hostname: str, port: int):
    return socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)


def validate_public_url(url: str, resolver=None) -> str:
    """Return ``url`` if it is safe to fetch, else raise UnsafeURLError."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURLError("Please enter a valid website URL.")
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeURLError("Only http and https website URLs are supported.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("Website URLs with embedded credentials are not supported.")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeURLError("Please enter a valid website URL.")
    hostname = hostname.rstrip(".").lower()
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(".localhost"):
        raise UnsafeURLError("That website address is not allowed.")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        raise UnsafeURLError("Please enter a valid website URL.") from None

    # Literal IP hosts are checked directly without DNS.
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is not None:
        addresses = [literal]
    else:
        resolve = resolver or _default_resolver
        try:
            infos = resolve(hostname, port)
        except (OSError, UnicodeError):
            raise WebsiteFetchError("That website could not be reached.") from None
        addresses = []
        for info in infos:
            sockaddr = info[4]
            try:
                addresses.append(ipaddress.ip_address(sockaddr[0]))
            except (ValueError, IndexError, TypeError):
                continue
        if not addresses:
            raise WebsiteFetchError("That website could not be reached.")

    for address in addresses:
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
            or not address.is_global
        ):
            raise UnsafeURLError("That website address is not allowed.")
    return url.strip()


class _ValidatingRedirectHandler(HTTPRedirectHandler):
    """Validate every redirect target before following it."""

    def __init__(self, resolver=None):
        super().__init__()
        self._resolver = resolver
        self.redirect_count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.redirect_count += 1
        if self.redirect_count > MAX_REDIRECTS:
            raise WebsiteFetchError("That website redirected too many times.")
        target = urljoin(req.full_url, newurl)
        validate_public_url(target, resolver=self._resolver)
        return super().redirect_request(req, fp, code, msg, headers, target)


class _TextExtractor(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if not self._skip_depth:
            text = data.strip()
            if text:
                self._parts.append(text)

    def text(self) -> str:
        return "\n".join(self._parts)


def _decode(body: bytes, content_type: str) -> str:
    charset = "utf-8"
    for parameter in content_type.split(";")[1:]:
        parameter = parameter.strip()
        if parameter.lower().startswith("charset="):
            charset = parameter.split("=", 1)[1].strip().strip('"') or charset
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def fetch_website_text(url: str, *, resolver=None, opener=None) -> str:
    """Fetch a public website and return its readable text.

    ``resolver`` and ``opener`` are injectable so tests can run fully
    offline with mocked DNS and HTTP responses.
    """
    safe_url = validate_public_url(url, resolver=resolver)
    if opener is None:
        opener = build_opener(
            _ValidatingRedirectHandler(resolver=resolver),
            HTTPSHandler(context=ssl.create_default_context()),
        )
    request = Request(
        safe_url,
        headers={
            "User-Agent": "AI-Chatbots-and-Agents web-video-summarizer",
            "Accept": "text/html, text/plain, application/xhtml+xml",
        },
    )
    try:
        with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            # Final URL after redirects is revalidated as defence in depth.
            final_url = response.geturl() if hasattr(response, "geturl") else safe_url
            validate_public_url(final_url, resolver=resolver)
            content_type = ""
            headers = getattr(response, "headers", None)
            if headers is not None:
                content_type = headers.get("Content-Type", "") or ""
            media_type = content_type.split(";")[0].strip().lower()
            if media_type not in ALLOWED_CONTENT_TYPES:
                raise WebsiteFetchError("That website did not return readable text.")
            body = response.read(MAX_DOWNLOAD_BYTES + 1)
    except (UnsafeURLError, WebsiteFetchError):
        raise
    except HTTPError:
        raise WebsiteFetchError("That website could not be loaded.") from None
    except (URLError, TimeoutError, OSError, ssl.SSLError):
        raise WebsiteFetchError("That website could not be reached securely.") from None

    if len(body) > MAX_DOWNLOAD_BYTES:
        raise WebsiteFetchError("That website page is too large to summarize.")
    decoded = _decode(body, content_type)
    if media_type == "text/plain":
        text = decoded.strip()
    else:
        extractor = _TextExtractor()
        extractor.feed(decoded)
        text = extractor.text().strip()
    if not text:
        raise WebsiteFetchError("No readable text was found on that website.")
    return text
