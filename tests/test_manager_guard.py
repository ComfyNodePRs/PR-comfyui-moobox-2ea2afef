import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from manager.core.guard import is_allowed

HOST = {"Host": "127.0.0.1:8188"}


class GuardTests(unittest.TestCase):
    def check(self, expected, **headers):
        self.assertIs(is_allowed({**HOST, **headers}), expected, headers)

    def test_fetch_site_same_origin_and_none_pass(self):
        self.check(True, **{"Sec-Fetch-Site": "same-origin"})
        self.check(True, **{"Sec-Fetch-Site": "NONE", "Origin": "https://evil.example"})

    def test_extension_origins_pass(self):
        for scheme in ("chrome-extension", "moz-extension", "safari-web-extension"):
            self.check(True, **{"Sec-Fetch-Site": "cross-site", "Origin": f"{scheme}://abc"})

    def test_ui_client_header_needs_an_absent_or_same_host_origin(self):
        self.check(True, **{"X-LM-Client": "lm-ui", "Sec-Fetch-Site": "same-site"})
        self.check(True, **{"X-LM-Client": "lm-ui", "Sec-Fetch-Site": "same-site", "Origin": "http://127.0.0.1:8188"})
        self.check(True, **{"X-LM-Client": "lm-ui", "Origin": "https://127.0.0.1:8188"})
        self.check(False, **{"X-LM-Client": "lm-ui", "Origin": "http://evil.example"})
        self.check(False, **{"X-LM-Client": "lm-ui", "Origin": "http://127.0.0.1:3000"})
        self.check(False, **{"X-LM-Client": "lm-ui", "Origin": "null"})
        self.check(False, **{"X-LM-Client": "lm-ui", "Origin": "http://127.0.0.1:8188@evil.example"})

    def test_malformed_client_header_counts_as_absent(self):
        self.check(False, **{"X-LM-Client": "bad value!", "Sec-Fetch-Site": "cross-site"})
        self.check(False, **{"X-LM-Client": "", "Origin": "http://evil.example"})
        self.check(False, **{"X-LM-Client": "a" * 65, "Sec-Fetch-Site": "same-site"})

    def test_clients_without_browser_headers_pass(self):
        self.check(True)

    def test_cross_site_without_proof_is_blocked(self):
        self.check(False, **{"Sec-Fetch-Site": "cross-site"})
        self.check(False, **{"Sec-Fetch-Site": "same-site"})
        self.check(False, **{"Origin": "http://evil.example"})

    def test_header_lookup_ignores_case(self):
        from aiohttp.test_utils import make_mocked_request
        request = make_mocked_request("GET", "/", headers={"sec-fetch-site": "cross-site", "origin": "http://evil.example", "x-lm-client": "lm-ui", "host": "h:1"})
        self.assertFalse(is_allowed(request.headers))
        request = make_mocked_request("GET", "/", headers={"sec-fetch-site": "same-origin"})
        self.assertTrue(is_allowed(request.headers))


class GuardAdapterTests(unittest.TestCase):
    def test_blocked_answer_is_json_403_with_code(self):
        import json
        from aiohttp.test_utils import make_mocked_request
        from manager.http.guard import guard
        blocked = guard(make_mocked_request("GET", "/", headers={"Sec-Fetch-Site": "cross-site"}))
        self.assertEqual(blocked.status, 403)
        self.assertEqual(json.loads(blocked.text)["code"], "csrf_blocked")
        self.assertIsNone(guard(make_mocked_request("GET", "/", headers={"Sec-Fetch-Site": "same-origin"})))
        self.assertIsNone(guard(make_mocked_request("POST", "/", headers={"Sec-Fetch-Site": "cross-site"})))


if __name__ == "__main__":
    unittest.main()
