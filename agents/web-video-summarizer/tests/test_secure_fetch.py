"""Offline tests for secure website loading. DNS and HTTP are mocked."""

import io
import unittest
from email.message import Message
from unittest import mock

import secure_fetch
from secure_fetch import (
    MAX_DOWNLOAD_BYTES,
    UnsafeURLError,
    WebsiteFetchError,
    fetch_website_text,
    validate_public_url,
)


def resolver_for(addresses):
    def resolve(hostname, port):
        return [(2, 1, 6, "", (address, port)) for address in addresses]

    return resolve


PUBLIC = resolver_for(["93.184.216.34"])


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200, content_type="text/html; charset=utf-8",
                 location=None):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        if content_type:
            self.headers["Content-Type"] = content_type
        if location:
            self.headers["Location"] = location
        self.close_calls = 0

    def close(self):
        self.close_calls += 1
        super().close()


class FakeTransport:
    """Returns queued responses and records validated targets."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.targets = []
        self.timeouts = []

    def __call__(self, target, timeout):
        self.targets.append(target)
        self.timeouts.append(timeout)
        return self.responses.pop(0)


class ValidatePublicUrlTests(unittest.TestCase):
    def test_public_https_url_is_allowed(self):
        url = "https://example.com/article"
        self.assertEqual(validate_public_url(url, resolver=PUBLIC), url)

    def test_non_http_schemes_are_rejected(self):
        for url in ("file:///etc/passwd", "ftp://example.com/x", "gopher://example.com/"):
            with self.subTest(url=url), self.assertRaises(UnsafeURLError):
                validate_public_url(url, resolver=PUBLIC)

    def test_embedded_credentials_are_rejected(self):
        with self.assertRaises(UnsafeURLError):
            validate_public_url("https://user:pass@example.com/", resolver=PUBLIC)

    def test_localhost_is_rejected_without_dns(self):
        with self.assertRaises(UnsafeURLError):
            validate_public_url("http://localhost:8501/", resolver=PUBLIC)

    def test_private_and_metadata_addresses_are_rejected(self):
        for address in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1"):
            with self.subTest(address=address), self.assertRaises(UnsafeURLError):
                validate_public_url(
                    "https://example.com/", resolver=resolver_for([address])
                )

    def test_mixed_public_and_private_resolution_is_rejected(self):
        resolver = resolver_for(["93.184.216.34", "10.0.0.5"])
        with self.assertRaises(UnsafeURLError):
            validate_public_url("https://example.com/", resolver=resolver)

    def test_literal_private_ip_is_rejected(self):
        with self.assertRaises(UnsafeURLError):
            validate_public_url("http://169.254.169.254/latest/meta-data/")

    def test_percent_encoded_ip_literal_is_rejected(self):
        # Encoded forms of 127.0.0.1 and the metadata address must not
        # reach DNS or the transport, even with a public mocked resolver.
        for url in (
            "http://%31%32%37.0.0.1/",
            "http://127%2e0%2e0%2e1/",
            "http://%31%36%39.254.169.254/latest/meta-data/",
            "https://example%2ecom/",
        ):
            with self.subTest(url=url), self.assertRaises(UnsafeURLError):
                validate_public_url(url, resolver=PUBLIC)

    def test_site_local_ipv6_is_rejected(self):
        with self.assertRaises(UnsafeURLError):
            validate_public_url("http://[fec0::1]/")
        with self.assertRaises(UnsafeURLError):
            validate_public_url(
                "https://example.com/", resolver=resolver_for(["fec0::1"])
            )

    def test_malformed_url_is_rejected_with_safe_error(self):
        with self.assertRaises(UnsafeURLError):
            validate_public_url("http://[bad", resolver=PUBLIC)

    def test_semicolon_parameters_and_non_ascii_path_are_kept(self):
        target = secure_fetch._validate_target(
            "https://example.com/article;version=2?x=1", resolver=PUBLIC
        )
        self.assertEqual(target.path, "/article;version=2?x=1")
        target = secure_fetch._validate_target(
            "https://example.com/wiki/\u65e5\u672c", resolver=PUBLIC
        )
        self.assertEqual(target.path, "/wiki/%E6%97%A5%E6%9C%AC")

    def test_alternate_numeric_ip_forms_are_rejected(self):
        for url in (
            "http://2130706433/",
            "http://0x7f000001/",
            "http://0177.0.0.1/",
            "http://127.1/",
        ):
            with self.subTest(url=url), self.assertRaises(UnsafeURLError):
                validate_public_url(url, resolver=PUBLIC)


class FetchWebsiteTextTests(unittest.TestCase):
    def test_html_text_is_extracted_without_scripts(self):
        body = (
            b"<html><head><title>Hidden</title></head><body>"
            b"<h1>Hello</h1><script>alert(1)</script><p>World</p></body></html>"
        )
        response = FakeResponse(body)
        transport = FakeTransport(response)
        text = fetch_website_text(
            "https://example.com/", resolver=PUBLIC, transport=transport
        )
        self.assertEqual(text, "Hello\nWorld")
        self.assertLessEqual(transport.timeouts[0], 10)
        self.assertEqual(response.close_calls, 1)

    def test_omitted_closing_head_tag_still_returns_body_text(self):
        body = b"<head><title>T</title><body><p>Article</p>"
        transport = FakeTransport(FakeResponse(body))
        self.assertEqual(
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport),
            "Article",
        )

    def test_malformed_charset_falls_back_to_utf8(self):
        body = "<p>caf\u00e9</p>".encode("utf-8")
        transport = FakeTransport(
            FakeResponse(body, content_type="text/html; charset=\x00bad")
        )
        self.assertEqual(
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport),
            "caf\u00e9",
        )

    def test_malformed_redirect_location_is_a_safe_error(self):
        redirect = FakeResponse(b"go", status=302, location="http://[bad")
        transport = FakeTransport(redirect)
        with self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(redirect.close_calls, 1)

    def test_slow_drip_download_stops_at_deadline(self):
        class DripResponse(FakeResponse):
            def read1(self, amount=-1):
                return b"x"

        transport = FakeTransport(DripResponse(b"", content_type="text/plain"))
        with mock.patch.object(
            secure_fetch, "REQUEST_TIMEOUT_SECONDS", 0.05
        ), self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)

    def test_delayed_body_chunk_after_deadline_is_rejected(self):
        now = [100.0]

        class DelayedResponse(FakeResponse):
            def read1(self, amount=-1):
                now[0] += 11
                return b"late text"

        response = DelayedResponse(b"", content_type="text/plain")
        transport = FakeTransport(response)
        with mock.patch.object(
            secure_fetch.time, "monotonic", lambda: now[0]
        ), self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(response.close_calls, 1)

    def test_delayed_headers_after_deadline_are_rejected(self):
        now = [100.0]
        response = FakeResponse(b"<p>late</p>")

        class DelayedTransport(FakeTransport):
            def __call__(self, target, timeout):
                now[0] += timeout + 1
                return super().__call__(target, timeout)

        transport = DelayedTransport(response)
        with mock.patch.object(
            secure_fetch.time, "monotonic", lambda: now[0]
        ), self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(response.close_calls, 1)

    def test_plain_text_is_returned(self):
        transport = FakeTransport(
            FakeResponse(b"  plain summary text  ", content_type="text/plain")
        )
        self.assertEqual(
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport),
            "plain summary text",
        )

    def test_non_text_content_type_is_rejected_and_closed(self):
        response = FakeResponse(b"%PDF-1.4", content_type="application/pdf")
        transport = FakeTransport(response)
        with self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(response.close_calls, 1)

    def test_oversized_download_is_rejected(self):
        transport = FakeTransport(
            FakeResponse(b"x" * (MAX_DOWNLOAD_BYTES + 1), content_type="text/plain")
        )
        with self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)

    def test_redirect_body_is_closed_before_next_hop(self):
        redirect = FakeResponse(b"redirecting", status=302,
                                location="https://example.com/final")
        final = FakeResponse(b"<p>done</p>")
        closed_before_second_hop = []

        class CheckingTransport(FakeTransport):
            def __call__(self, target, timeout):
                if self.targets:
                    closed_before_second_hop.append(redirect.close_calls)
                return super().__call__(target, timeout)

        transport = CheckingTransport(redirect, final)
        text = fetch_website_text("https://example.com/", resolver=PUBLIC,
                                  transport=transport)
        self.assertEqual(text, "done")
        self.assertEqual(closed_before_second_hop, [1])
        self.assertEqual(final.close_calls, 1)
        self.assertEqual(transport.targets[1].path, "/final")

    def test_redirect_to_private_address_is_rejected_and_closed(self):
        redirect = FakeResponse(b"go", status=302,
                                location="http://169.254.169.254/")
        transport = FakeTransport(redirect)
        with self.assertRaises(UnsafeURLError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(redirect.close_calls, 1)
        self.assertEqual(len(transport.targets), 1)

    def test_redirect_to_percent_encoded_ip_is_rejected(self):
        redirect = FakeResponse(b"go", status=302,
                                location="http://%31%32%37.0.0.1/")
        transport = FakeTransport(redirect)
        with self.assertRaises(UnsafeURLError):
            fetch_website_text("https://example.com/", resolver=PUBLIC,
                               transport=transport)
        self.assertEqual(redirect.close_calls, 1)

    def test_unsafe_url_never_reaches_transport(self):
        transport = FakeTransport(FakeResponse(b"<p>x</p>"))
        with self.assertRaises(UnsafeURLError):
            fetch_website_text(
                "https://example.com/",
                resolver=resolver_for(["127.0.0.1"]),
                transport=transport,
            )
        self.assertEqual(transport.targets, [])

    def test_dns_rebinding_cannot_change_pinned_address(self):
        # First resolution is public, a second would be private. The
        # target handed to the transport must carry only the validated
        # public address, and DNS must be consulted once for the hop.
        calls = []

        def rebinding_resolver(hostname, port):
            calls.append(hostname)
            address = "93.184.216.34" if len(calls) == 1 else "127.0.0.1"
            return [(2, 1, 6, "", (address, port))]

        transport = FakeTransport(FakeResponse(b"<p>pinned</p>"))
        text = fetch_website_text("https://example.com/", resolver=rebinding_resolver,
                                  transport=transport)
        self.assertEqual(text, "pinned")
        self.assertEqual(calls, ["example.com"])
        self.assertEqual(
            transport.targets[0].addresses, ((2, ("93.184.216.34", 443)),)
        )
        self.assertEqual(transport.targets[0].hostname, "example.com")


class PinnedTransportTests(unittest.TestCase):
    def test_https_connects_to_pinned_ip_with_original_tls_hostname(self):
        target = secure_fetch._validate_target(
            "https://example.com/article?x=1", resolver=PUBLIC
        )
        raw_socket = mock.Mock()
        wrapped_socket = mock.Mock()
        context = mock.Mock()
        context.wrap_socket.return_value = wrapped_socket
        connection = mock.Mock()
        response = mock.Mock(status=200)
        connection.getresponse.return_value = response

        with mock.patch.object(
            secure_fetch.socket, "socket", return_value=raw_socket
        ) as socket_factory, mock.patch.object(
            secure_fetch.http.client, "HTTPConnection", return_value=connection
        ):
            result = secure_fetch._open_pinned(target, 5, ssl_context=context)

        socket_factory.assert_called_once_with(2, secure_fetch.socket.SOCK_STREAM)
        raw_socket.connect.assert_called_once_with(("93.184.216.34", 443))
        context.wrap_socket.assert_called_once_with(
            raw_socket, server_hostname="example.com"
        )
        self.assertIs(connection.sock, wrapped_socket)
        connection.putrequest.assert_called_once_with(
            "GET", "/article?x=1", skip_host=True, skip_accept_encoding=True
        )
        connection.putheader.assert_any_call("Host", "example.com")
        self.assertEqual(result.status, 200)
        result.close()
        response.close.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_delayed_connection_consumes_the_whole_budget(self):
        target = secure_fetch._validate_target(
            "https://example.com/", resolver=PUBLIC
        )
        now = [100.0]
        raw_socket = mock.Mock()
        raw_socket.connect.side_effect = lambda sockaddr: now.__setitem__(
            0, now[0] + 6
        )
        context = mock.Mock()
        with mock.patch.object(
            secure_fetch.time, "monotonic", lambda: now[0]
        ), mock.patch.object(
            secure_fetch.socket, "socket", return_value=raw_socket
        ):
            with self.assertRaises(WebsiteFetchError):
                secure_fetch._open_pinned(target, 5, ssl_context=context)
        raw_socket.settimeout.assert_called_once_with(5)
        context.wrap_socket.assert_not_called()
        raw_socket.close.assert_called_once_with()

    def test_delayed_response_headers_are_rejected_and_closed(self):
        target = secure_fetch._validate_target(
            "https://example.com/", resolver=PUBLIC
        )
        now = [100.0]
        raw_socket = mock.Mock()
        wrapped_socket = mock.Mock()
        context = mock.Mock()
        context.wrap_socket.return_value = wrapped_socket
        connection = mock.Mock()
        response = mock.Mock(status=200)

        def delayed_headers():
            now[0] += 6
            return response

        connection.getresponse.side_effect = delayed_headers
        with mock.patch.object(
            secure_fetch.time, "monotonic", lambda: now[0]
        ), mock.patch.object(
            secure_fetch.socket, "socket", return_value=raw_socket
        ), mock.patch.object(
            secure_fetch.http.client, "HTTPConnection", return_value=connection
        ):
            with self.assertRaises(WebsiteFetchError):
                secure_fetch._open_pinned(target, 5, ssl_context=context)
        response.close.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_timeout_budget_is_shared_across_addresses(self):
        target = secure_fetch._validate_target(
            "http://example.com/",
            resolver=resolver_for(["93.184.216.34", "93.184.216.35"]),
        )
        now = [100.0]
        first_socket = mock.Mock()
        second_socket = mock.Mock()

        def slow_refusal(sockaddr):
            now[0] += 4
            raise OSError("connection refused")

        first_socket.connect.side_effect = slow_refusal
        connection = mock.Mock()
        connection.getresponse.return_value = mock.Mock(status=200)
        with mock.patch.object(
            secure_fetch.time, "monotonic", lambda: now[0]
        ), mock.patch.object(
            secure_fetch.socket,
            "socket",
            side_effect=[first_socket, second_socket],
        ), mock.patch.object(
            secure_fetch.http.client, "HTTPConnection", return_value=connection
        ):
            result = secure_fetch._open_pinned(target, 5)
        self.assertEqual(result.status, 200)
        # The second address only gets the second that is left, not a
        # fresh five second allowance.
        second_socket.settimeout.assert_any_call(1.0)
        first_socket.close.assert_called_once_with()

    def test_response_timeout_survives_connection_close(self):
        # HTTPConnection detaches its socket when the response says close.
        # The response's file still owns the open socket until it is consumed.
        import http.client
        import socket

        client, server = socket.socketpair()
        try:
            client.settimeout(5)
            connection = http.client.HTTPConnection("example.com")
            connection.sock = client
            connection.request("GET", "/")
            server.recv(4096)
            server.sendall(
                b"HTTP/1.1 200 OK\r\nConnection: close\r\n"
                b"Content-Length: 2\r\n\r\nx"
            )
            response = connection.getresponse()
            with secure_fetch._PinnedResponse(connection, response, client) as pinned:
                self.assertIsNone(connection.sock)
                pinned.set_timeout(0.05)
                self.assertEqual(client.gettimeout(), 0.05)
        finally:
            client.close()
            server.close()

    def test_https_certificate_failure_is_rejected(self):
        target = secure_fetch._validate_target(
            "https://example.com/", resolver=PUBLIC
        )
        raw_socket = mock.Mock()
        context = mock.Mock()
        context.wrap_socket.side_effect = secure_fetch.ssl.SSLCertVerificationError(
            "certificate verify failed"
        )
        with mock.patch.object(
            secure_fetch.socket, "socket", return_value=raw_socket
        ), mock.patch.object(
            secure_fetch.ssl, "create_default_context", return_value=context
        ) as create_context:
            with self.assertRaises(WebsiteFetchError):
                secure_fetch._open_pinned(target, 5)
        create_context.assert_called_once_with()
        context.wrap_socket.assert_called_once_with(
            raw_socket, server_hostname="example.com"
        )
        raw_socket.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
