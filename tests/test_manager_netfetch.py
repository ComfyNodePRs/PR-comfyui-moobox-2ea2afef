"""The SSRF rules of set-preview-from-url (10.5 and AGENTS.md), tested on the fetcher with an injected resolver and connector."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core import netfetch
from manager.core.netfetch import Response
from manager.core.sidecar import DetailError

PNG = b"\x89PNG\r\n\x1a\n" + bytes(64)
PUBLIC = "93.184.216.34"


class Fetch(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.target = os.path.join(directory.name, "download.part")
        self.connections = []
        self.addresses = {"image.example.com": [PUBLIC], "other.example.org": [PUBLIC]}
        self.replies = []

    def resolver(self, host):
        return self.addresses.get(host, [])

    def connect(self, scheme, host, address, path, headers, timeout):
        self.connections.append((scheme, host, address, path, headers))
        return self.replies.pop(0)

    def fetch(self, url="https://image.example.com/a.jpeg", resolver=None):
        return netfetch.download(url, self.target, resolver or self.resolver, self.connect)

    def refused(self, code, url="https://image.example.com/a.jpeg", resolver=None):
        with self.assertRaises(DetailError) as caught:
            self.fetch(url, resolver)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_any_public_http_or_https_host_is_fetched(self):
        for url, scheme in (("https://image.example.com/a.jpeg", "https"), ("http://image.example.com/a.jpeg?x=1", "http"), ("https://other.example.org:443/p", "https")):
            self.connections.clear()
            self.replies = [Response(200, {}, iter([PNG]))]
            self.assertEqual(self.fetch(url), len(PNG))
            self.assertEqual((self.connections[0][0], self.connections[0][2]), (scheme, PUBLIC))

    def test_private_loopback_link_local_and_reserved_addresses_are_refused_before_connecting(self):
        for address in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "100.64.0.1", "192.168.1.1", "172.16.0.1", "0.0.0.0", "224.0.0.1", "240.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:10.0.0.1", "::ffff:127.0.0.1"):
            self.addresses["image.example.com"] = [address]
            self.refused("forbidden_url")
            self.assertEqual(self.connections, [], address)

    def test_one_private_address_among_public_ones_refuses_the_host(self):
        self.addresses["image.example.com"] = [PUBLIC, "10.0.0.5"]
        self.refused("forbidden_url")
        self.assertEqual(self.connections, [])

    def test_a_host_that_does_not_resolve_is_refused(self):
        self.addresses["image.example.com"] = []
        self.refused("forbidden_url")

    def test_literal_ip_hosts_are_judged_by_their_address(self):
        for url in ("http://127.0.0.1/a.jpeg", "https://10.1.2.3/a", "http://169.254.169.254/latest/meta-data", "http://[::1]/a", "http://[fe80::1]/a", "http://0.0.0.0/a", "http://2130706433/a"):
            self.refused("forbidden_url", url, netfetch.system_resolver)
        self.assertEqual(self.connections, [])
        self.replies = [Response(200, {}, iter([PNG]))]
        self.assertEqual(self.fetch(f"http://{PUBLIC}/a.png", netfetch.system_resolver), len(PNG))

    def test_other_schemes_ports_and_credentials_are_refused(self):
        for url in ("ftp://image.example.com/a", "file:///etc/passwd", "gopher://image.example.com/", "https://user:pw@image.example.com/a.jpeg", "https://image.example.com:8443/a.jpeg",
                    "http://image.example.com:443/a", "https://image.example.com:80/a", "", "https://", "https://image.example.com:99999/a", "https://image.example.com/" + "a" * 2000):
            self.refused("forbidden_url", url)
        self.assertEqual(self.connections, [])

    def test_a_redirect_to_a_private_address_is_refused(self):
        for target in ("https://internal.example.net/b", "http://127.0.0.1/b", "http://169.254.169.254/latest", "http://[::1]/b", "http://10.0.0.5/b"):
            self.connections.clear()
            self.addresses["internal.example.net"] = ["10.0.0.5"]
            self.replies = [Response(302, {"location": target}, iter([]))]
            self.refused("forbidden_url", resolver=lambda host: netfetch.system_resolver(host) if host[0].isdigit() or host[0] == "[" else self.resolver(host))
            self.assertEqual(len(self.connections), 1, target)

    def test_a_redirect_to_another_scheme_port_or_credentials_is_refused(self):
        for location in ("ftp://image.example.com/a", "https://image.example.com:8443/a", "https://u:p@image.example.com/a", "file:///etc/passwd"):
            self.connections.clear()
            self.replies = [Response(302, {"location": location}, iter([]))]
            self.refused("forbidden_url")
            self.assertEqual(len(self.connections), 1, location)

    def test_redirects_to_other_public_hosts_and_relative_paths_are_followed(self):
        self.replies = [Response(301, {"location": "/b.png"}, iter([])), Response(302, {"location": "http://other.example.org/c.png"}, iter([])), Response(200, {}, iter([PNG]))]
        self.assertEqual(self.fetch(), len(PNG))
        self.assertEqual([(entry[1], entry[3]) for entry in self.connections], [("image.example.com", "/a.jpeg"), ("image.example.com", "/b.png"), ("other.example.org", "/c.png")])

    def test_more_than_three_redirects_fail(self):
        self.replies = [Response(302, {"location": "https://image.example.com/b.jpeg"}, iter([])) for _ in range(4)]
        self.assertEqual(self.refused("download_failed").status, 502)
        self.assertEqual(len(self.connections), 4)

    def test_status_errors_and_network_errors_are_download_failures(self):
        self.replies = [Response(404, {}, iter([]))]
        self.refused("download_failed")

        def broken(*args):
            raise OSError("connection reset")
        self.connect = broken
        self.refused("download_failed")

    def test_an_oversized_body_stops_at_the_limit_of_its_kind(self):
        self.replies = [Response(200, {}, iter([b"\x89PNG\r\n\x1a\n" + bytes(1_000_000)] * 21))]
        self.assertEqual(self.refused("too_large").status, 413)
        self.replies = [Response(200, {}, iter([b"\x00\x00\x00\x18ftypmp42" + bytes(1_000_000)] * 30))]
        self.assertEqual(self.fetch(), os.path.getsize(self.target))
        self.replies = [Response(200, {}, iter([b"\x00\x00\x00\x18ftypmp42" + bytes(1_000_000)] * 101))]
        self.assertEqual(self.refused("too_large").status, 413)

    def test_a_non_image_body_is_stored_and_refused_by_the_content_check(self):
        from manager.core import previews
        self.replies = [Response(200, {"content-type": "image/png"}, iter([b"<!doctype html><title>x</title>"]))]
        self.fetch()
        with self.assertRaises(DetailError) as caught:
            previews.prepare(self.target)
        self.assertEqual(caught.exception.code, "unsupported_media")

    def test_no_cookies_credentials_or_api_keys_are_sent_and_the_address_is_pinned(self):
        self.replies = [Response(200, {}, iter([PNG]))]
        self.fetch()
        _, host, address, _, headers = self.connections[0]
        self.assertEqual((host, address), ("image.example.com", PUBLIC))
        self.assertTrue(all(key.lower() not in ("cookie", "authorization", "x-api-key") for key in headers))

    def test_the_default_connector_is_never_used_by_the_tests(self):
        self.assertNotEqual(self.connect, netfetch.connector)


if __name__ == "__main__":
    unittest.main()
