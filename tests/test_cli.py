import unittest
from io import StringIO
from unittest.mock import patch

from github_searcher.cli import anthropic_model, build_parser, main
from github_searcher.github_client import GitHubRateLimitError


class CliTests(unittest.TestCase):
    def test_parser_accepts_mvp_options(self):
        args = build_parser().parse_args(
            ["agent observability", "--limit", "7", "--format", "json"]
        )

        self.assertEqual(args.topic, "agent observability")
        self.assertEqual(args.limit, 7)
        self.assertEqual(args.format, "json")

    def test_openai_is_default_provider(self):
        args = build_parser().parse_args(["agent observability"])

        self.assertEqual(args.provider, "openai")

    def test_anthropic_model_can_be_overridden_by_environment(self):
        with patch.dict("os.environ", {"ANTHROPIC_MODEL": "claude-custom"}):
            self.assertEqual(anthropic_model("claude-default"), "claude-custom")

    def test_main_reports_github_error_without_traceback(self):
        stderr = StringIO()
        with patch(
            "github_searcher.github_client.GitHubClient.search",
            side_effect=GitHubRateLimitError("rate limit exceeded"),
        ), patch("sys.stderr", stderr):
            status = main(["agent observability", "--offline-summary"])

        self.assertEqual(status, 2)
        self.assertIn("rate limit exceeded", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
