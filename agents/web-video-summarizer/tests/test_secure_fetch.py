"""Offline tests for secure website loading. DNS and HTTP are mocked."""

import io
import unittest
from email.message import Message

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
    def __init__(self, body, content_type="text/html; charset=utf-8", url="https://example.com/"):
        super().__init__(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


class FakeOpener:
    def __init__(self, response):
        self.response = response
        self.opened = []

    def open(self, request, timeout=None):
        self.opened.append((request.full_url, timeout))
        return self.response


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


class FetchWebsiteTextTests(unittest.TestCase):
    def test_html_text_is_extracted_without_scripts(self):
        body = (
            b"<html><head><title>Hidden</title></head><body>"
            b"<h1>Hello</h1><script>alert(1)</script><p>World</p></body></html>"
        )
        opener = FakeOpener(FakeResponse(body))
        text = fetch_website_text(
            "https://example.com/", resolver=PUBLIC, opener=opener
        )
        self.assertEqual(text, "Hello\nWorld")
        self.assertEqual(opener.opened[0][1], 10)

    def test_plain_text_is_returned(self):
        opener = FakeOpener(
            FakeResponse(b"  plain summary text  ", content_type="text/plain")
        )
        self.assertEqual(
            fetch_website_text("https://example.com/", resolver=PUBLIC, opener=opener),
            "plain summary text",
        )

    def test_non_text_content_type_is_rejected(self):
        opener = FakeOpener(
            FakeResponse(b"%PDF-1.4", content_type="application/pdf")
        )
        with self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC, opener=opener)

    def test_oversized_download_is_rejected(self):
        opener = FakeOpener(
            FakeResponse(b"x" * (MAX_DOWNLOAD_BYTES + 1), content_type="text/plain")
        )
        with self.assertRaises(WebsiteFetchError):
            fetch_website_text("https://example.com/", resolver=PUBLIC, opener=opener)

    def test_redirect_to_private_address_is_rejected(self):
        # Simulates a redirect chain ending on an internal address: the
        # final URL is revalidated even if an opener followed redirects.
        opener = FakeOpener(
            FakeResponse(b"<p>secret</p>", url="http://169.254.169.254/")
        )
        with self.assertRaises(UnsafeURLError):
            fetch_website_text("https://example.com/", resolver=PUBLIC, opener=opener)

    def test_unsafe_url_never_reaches_opener(self):
        opener = FakeOpener(FakeResponse(b"<p>x</p>"))
        with self.assertRaises(UnsafeURLError):
            fetch_website_text(
                "https://example.com/",
                resolver=resolver_for(["127.0.0.1"]),
                opener=opener,
            )
        self.assertEqual(opener.opened, [])


if __name__ == "__main__":
    unittest.main()
