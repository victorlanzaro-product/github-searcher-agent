import unittest

from github_searcher.web import validate_search_request


class WebRequestTests(unittest.TestCase):
    def test_accepts_topic_and_bounded_limit(self):
        self.assertEqual(
            validate_search_request({"topic": "AI agent observability", "limit": 7}),
            ("AI agent observability", 7),
        )

    def test_rejects_blank_topic(self):
        with self.assertRaises(ValueError):
            validate_search_request({"topic": "   "})

    def test_rejects_limit_outside_ui_bounds(self):
        with self.assertRaises(ValueError):
            validate_search_request({"topic": "agents", "limit": 21})


if __name__ == "__main__":
    unittest.main()
