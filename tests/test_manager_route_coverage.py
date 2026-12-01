"""The route table of manager/ against route_coverage.json, in both directions."""
import unittest

from route_coverage import compare


class Coverage(unittest.TestCase):
    def test_registered_routes_match_the_coverage_list(self):
        result = compare()
        self.assertEqual({tuple(item) for item in result["missing"]}, set(), "built routes that are not registered")
        self.assertEqual(result["unexpected"], [], "registered routes the list does not name")
        self.assertEqual(result["built_but_registered"], [], "routes that must not exist")


if __name__ == "__main__":
    unittest.main()
