"""Secure website loading for the web and video summarizer.

Standard library only. Every URL, including each redirect target, is
validated before any request is made:

* only ``http`` and ``https`` schemes, with no embedded credentials
* percent encoded hostnames are rejected, so an encoded IP literal cannot
  slip past the address checks in a form the HTTP client later decodes
* the hostname is resolved once per hop and every resolved address must be
  a public unicast address (private, loopback, link local, multicast,
  reserved and unspecified addresses are rejected, which blocks SSRF
  targets such as cloud metadata endpoints)
* the TCP connection is pinned to one of those validated addresses, so a
  second DNS answer cannot rebind the request to a private address after
  validation; for https the TLS handshake still uses the original hostname
  for SNI and certificate verification, and the Host header keeps the
  original hostname
* redirect response bodies are closed before the next hop is requested
* requests time out, downloads are size capped, and only textual content
  types are accepted

Errors raised to callers carry safe, generic messages. Internal details
such as resolved addresses are never included.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlparse

MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 10
MAX_REDIRECTS = 5
ALLOWED_CONTENT_TYPES = {
    "text/html",
    "text/plain",
    "application/xhtml+xml",
}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_BLOCKED_HOSTNAMES = {"localhost"}
# Deprecated site local IPv6 range. ipaddress reports these addresses as
# global, so the generic checks below do not reject them.
_BLOCKED_NETWORKS = (ipaddress.ip_network("fec0::/10"),)
# Numeric host forms that inet_aton style parsers accept as IPv4 addresses,
# such as 2130706433, 0x7f000001, 0177.0.0.1 and 127.1.
_NUMERIC_HOST_RE = re.compile(
    r"^(0[xX][0-9a-fA-F]+|[0-9]+)(\.(0[xX][0-9a-fA-F]+|[0-9]+))*$"
)


class UnsafeURLError(ValueError):
    """The URL is not safe to fetch."""


class WebsiteFetchError(RuntimeError):
    """The website could not be loaded safely."""


@dataclass(frozen=True)
class _ValidatedTarget:
    """A URL plus the exact addresses its connection may use."""

    url: str
    scheme: str
    hostname: str  # ASCII (IDNA) hostname for Host header and TLS SNI
    port: int
    path: str  # request target, path plus query
    # (family, sockaddr) pairs, every address already checked public.
    addresses: tuple


def _default_resolver(hostname: str, port: int):
    return socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)


def _normalise_hostname(raw_hostname: str) -> str:
    if "%" in raw_hostname:
        # A percent encoded hostname such as %31%32%37.0.0.1 is not a valid
        # DNS name, and some clients decode it back to an IP literal after
        # validation. Reject it outright instead of guessing at decoding.
        raise UnsafeURLError("That website address is not allowed.")
    hostname = raw_hostname.rstrip(".").lower()
    if not hostname:
        raise UnsafeURLError("Please enter a valid website URL.")
    try:
        return hostname.encode("idna").decode("ascii")
    except (UnicodeError, ValueError):
        raise UnsafeURLError("Please enter a valid website URL.") from None


def _literal_addresses(hostname: str, port: int):
    """Return address pairs if hostname is an IP literal, else None."""
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    if literal is None and _NUMERIC_HOST_RE.match(hostname):
        try:
            literal = ipaddress.ip_address(socket.inet_aton(hostname))
        except OSError:
            literal = None
    if literal is None:
        return None
    if isinstance(literal, ipaddress.IPv6Address):
        return ((socket.AF_INET6, (str(literal), port, 0, 0)),)
    return ((socket.AF_INET, (str(literal), port)),)


def _validate_target(url: str, resolver=None) -> _ValidatedTarget:
    if not isinstance(url, str) or not url.strip():
        raise UnsafeURLError("Please enter a valid website URL.")
    cleaned = url.strip()
    if any(ord(char) <= 0x20 or ord(char) == 0x7F for char in cleaned):
        raise UnsafeURLError("Please enter a valid website URL.")
    try:
        parsed = urlparse(cleaned)
        raw_hostname = parsed.hostname
        username = parsed.username
        password = parsed.password
    except ValueError:
        raise UnsafeURLError("Please enter a valid website URL.") from None
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeURLError("Only http and https website URLs are supported.")
    if username or password:
        raise UnsafeURLError("Website URLs with embedded credentials are not supported.")
    if not raw_hostname:
        raise UnsafeURLError("Please enter a valid website URL.")
    hostname = _normalise_hostname(raw_hostname)
    if hostname in _BLOCKED_HOSTNAMES or hostname.endswith(".localhost"):
        raise UnsafeURLError("That website address is not allowed.")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        raise UnsafeURLError("Please enter a valid website URL.") from None

    addresses = _literal_addresses(hostname, port)
    if addresses is None:
        resolve = resolver or _default_resolver
        try:
            infos = resolve(hostname, port)
        except (OSError, UnicodeError):
            raise WebsiteFetchError("That website could not be reached.") from None
        collected = []
        seen = set()
        for info in infos:
            try:
                family, sockaddr = info[0], info[4]
                address = ipaddress.ip_address(sockaddr[0])
            except (ValueError, IndexError, TypeError):
                continue
            key = (family, sockaddr)
            if key not in seen:
                seen.add(key)
                collected.append((family, sockaddr, address))
        if not collected:
            raise WebsiteFetchError("That website could not be reached.")
        addresses = tuple((family, sockaddr) for family, sockaddr, _ in collected)
        checked = [address for _, _, address in collected]
    else:
        checked = [ipaddress.ip_address(sockaddr[0]) for _, sockaddr in addresses]

    for address in checked:
        if any(address in network for network in _BLOCKED_NETWORKS):
            raise UnsafeURLError("That website address is not allowed.")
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

    path = parsed.path or "/"
    if parsed.params:
        path = f"{path};{parsed.params}"
    # Quote non ASCII characters so the request line is valid, while
    # keeping existing percent escapes and URL punctuation intact.
    path = quote(path, safe="/%:@&=+$,;~!'()*[]-._")
    if parsed.query:
        query = quote(parsed.query, safe="/?&=%+;:@$,~!'()*[]-._")
        path = f"{path}?{query}"
    return _ValidatedTarget(
        url=cleaned,
        scheme=parsed.scheme,
        hostname=hostname,
        port=port,
        path=path,
        addresses=addresses,
    )


def validate_public_url(url: str, resolver=None) -> str:
    """Return ``url`` if it is safe to fetch, else raise UnsafeURLError."""
    return _validate_target(url, resolver=resolver).url


class _PinnedResponse:
    """An HTTP response whose close also closes its connection."""

    def __init__(self, connection, response):
        self._connection = connection
        self._response = response
        self.status = response.status
        self.headers = response.headers

    def read(self, amount=-1):
        return self._response.read(amount)

    def read1(self, amount=-1):
        return self._response.read1(amount)

    def set_timeout(self, timeout):
        sock = getattr(self._connection, "sock", None)
        if sock is not None:
            sock.settimeout(timeout)

    def close(self):
        try:
            self._response.close()
        finally:
            self._connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


def _host_header(target: _ValidatedTarget) -> str:
    host = target.hostname
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = 443 if target.scheme == "https" else 80
    if target.port != default_port:
        host = f"{host}:{target.port}"
    return host


class _DeadlineExceeded(Exception):
    """The overall fetch deadline passed during a network phase."""


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise _DeadlineExceeded
    return remaining


def _open_pinned(target: _ValidatedTarget, timeout: float, ssl_context=None):
    """Connect only to a validated address, keeping TLS hostname checks.

    The socket is opened against the pinned IP from validation, so DNS is
    never consulted again for this hop. For https the socket is wrapped
    with ``server_hostname`` set to the original hostname, which drives
    both SNI and certificate hostname verification.

    ``timeout`` is one budget for the whole hop, not a fresh allowance
    per phase or per address: connecting, the TLS handshake, sending the
    request and reading the response headers all share it, and the
    socket timeout is refreshed to the time left before each phase.
    """
    context = ssl_context
    if target.scheme == "https" and context is None:
        context = ssl.create_default_context()
    deadline = time.monotonic() + timeout
    last_error = None
    for family, sockaddr in target.addresses:
        raw_socket = None
        sock = None
        connection = None
        response = None
        stop = False
        try:
            raw_socket = socket.socket(family, socket.SOCK_STREAM)
            sock = raw_socket
            raw_socket.settimeout(_remaining(deadline))
            raw_socket.connect(sockaddr)
            if target.scheme == "https":
                raw_socket.settimeout(_remaining(deadline))
                sock = context.wrap_socket(
                    raw_socket, server_hostname=target.hostname
                )
            sock.settimeout(_remaining(deadline))
            connection = http.client.HTTPConnection(
                target.hostname, target.port, timeout=_remaining(deadline)
            )
            connection.sock = sock
            connection.putrequest(
                "GET", target.path, skip_host=True, skip_accept_encoding=True
            )
            connection.putheader("Host", _host_header(target))
            connection.putheader(
                "User-Agent", "AI-Chatbots-and-Agents web-video-summarizer"
            )
            connection.putheader(
                "Accept", "text/html, text/plain, application/xhtml+xml"
            )
            connection.putheader("Connection", "close")
            sock.settimeout(_remaining(deadline))
            connection.endheaders()
            sock.settimeout(_remaining(deadline))
            response = connection.getresponse()
            _remaining(deadline)
            return _PinnedResponse(connection, response)
        except _DeadlineExceeded:
            last_error = TimeoutError("website fetch deadline exceeded")
            stop = True
        except (OSError, ssl.SSLError, http.client.HTTPException) as error:
            last_error = error
            stop = time.monotonic() >= deadline
        # This address failed; close everything it opened before trying
        # the next validated address with whatever time is left. The
        # connection owns the socket once assigned, and a wrapped socket
        # owns the raw one, so each layer is closed at most once.
        if response is not None:
            try:
                response.close()
            except Exception:
                pass
        closable = connection if connection is not None else sock
        if closable is not None:
            try:
                closable.close()
            except Exception:
                pass
        if stop:
            break
    raise WebsiteFetchError(
        "That website could not be reached securely."
    ) from last_error


class _TextExtractor(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            # A page may omit the closing head tag. Body content is
            # readable even when head was never closed explicitly.
            self._skip_depth = 0
        elif tag in self._SKIP_TAGS:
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
    except (LookupError, ValueError):
        return body.decode("utf-8", errors="replace")


def _read_body(response, deadline: float) -> bytes:
    """Read at most the download cap, stopping at the overall deadline.

    Reading in chunks with read1 where available means a server that
    drips a few bytes at a time cannot stretch the fetch past the
    deadline, because the remaining time is checked and the socket
    timeout is refreshed before every chunk.
    """
    read_chunk = getattr(response, "read1", None) or response.read
    chunks = []
    total = 0
    while total <= MAX_DOWNLOAD_BYTES:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WebsiteFetchError("That website could not be reached securely.")
        set_timeout = getattr(response, "set_timeout", None)
        if set_timeout is not None:
            set_timeout(remaining)
        chunk = read_chunk(min(65536, MAX_DOWNLOAD_BYTES + 1 - total))
        if time.monotonic() >= deadline:
            # Even a final chunk or EOF that only arrives after the
            # deadline is too late to use.
            raise WebsiteFetchError(
                "That website could not be reached securely."
            )
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def fetch_website_text(url: str, *, resolver=None, transport=None) -> str:
    """Fetch a public website and return its readable text.

    ``resolver`` and ``transport`` are injectable so tests can run fully
    offline. A transport receives the validated target, whose addresses
    are the only ones it may connect to, plus the remaining timeout, and
    returns a response with ``status``, ``headers``, ``read`` and
    ``close``. The default transport pins the connection to a validated
    address as described in the module docstring.
    """
    open_target = transport or _open_pinned
    deadline = time.monotonic() + REQUEST_TIMEOUT_SECONDS
    current_url = url
    redirects = 0
    while True:
        target = _validate_target(current_url, resolver=resolver)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise WebsiteFetchError("That website could not be reached securely.")
        response = open_target(target, remaining)
        try:
            if time.monotonic() >= deadline:
                # Headers that only arrive after the deadline, however
                # the transport produced them, are not used.
                raise WebsiteFetchError(
                    "That website could not be reached securely."
                )
            if response.status in _REDIRECT_STATUSES:
                location = ""
                if response.headers is not None:
                    location = response.headers.get("Location", "") or ""
                if not location:
                    raise WebsiteFetchError("That website could not be loaded.")
                redirects += 1
                if redirects > MAX_REDIRECTS:
                    raise WebsiteFetchError("That website redirected too many times.")
                try:
                    current_url = urljoin(target.url, location)
                except ValueError:
                    raise WebsiteFetchError(
                        "That website could not be loaded."
                    ) from None
                # The finally block closes this redirect body and its
                # connection before the next hop is requested.
                continue
            if not 200 <= response.status < 300:
                raise WebsiteFetchError("That website could not be loaded.")
            content_type = ""
            if response.headers is not None:
                content_type = response.headers.get("Content-Type", "") or ""
            media_type = content_type.split(";")[0].strip().lower()
            if media_type not in ALLOWED_CONTENT_TYPES:
                raise WebsiteFetchError("That website did not return readable text.")
            body = _read_body(response, deadline)
        except (UnsafeURLError, WebsiteFetchError):
            raise
        except (OSError, ssl.SSLError, http.client.HTTPException):
            raise WebsiteFetchError(
                "That website could not be reached securely."
            ) from None
        finally:
            response.close()
        break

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
