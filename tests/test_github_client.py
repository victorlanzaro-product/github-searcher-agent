import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from github_searcher.github_client import (
    GitHubAuthenticationError,
    GitHubClient,
    GitHubConnectionError,
    GitHubForbiddenError,
    GitHubHTTPError,
    GitHubNotFoundError,
    GitHubRateLimitError,
    GitHubServerError,
    GitHubTimeoutError,
    GitHubValidationError,
)


class _FakeResponse:
    def __init__(self, status, payload, headers=None):
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")
        self.headers = dict(headers or {})

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def _http_error(status, payload, headers=None):
    body = json.dumps(payload).encode("utf-8")
    return HTTPError(
        url="https://api.github.com/search/repositories",
        code=status,
        msg=payload.get("message", ""),
        hdrs=dict(headers or {}),
        fp=io.BytesIO(body),
    )


class _QueueOpener:
    """Fake urlopen replacement returning canned responses/errors, one per call."""

    def __init__(self, results):
        self._results = list(results)
        self.requests = []
        self.timeouts = []

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        result = self._results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class GitHubClientSearchTests(unittest.TestCase):
    def test_returns_items_from_single_page_when_no_next_link(self):
        opener = _QueueOpener(
            [_FakeResponse(200, {"items": [{"full_name": "acme/one"}]})]
        )
        client = GitHubClient(token="tok", opener=opener)

        result = client.search("agent observability", max_pages=3, per_page=10)

        self.assertEqual(result, [{"full_name": "acme/one"}])
        self.assertEqual(len(opener.requests), 1)

    def test_paginates_using_link_header_until_no_next(self):
        page1 = _FakeResponse(
            200,
            {"items": [{"full_name": "acme/one"}]},
            headers={
                "Link": '<https://api.github.com/search/repositories?q=x&page=2>; rel="next"'
            },
        )
        page2 = _FakeResponse(200, {"items": [{"full_name": "acme/two"}]})
        opener = _QueueOpener([page1, page2])
        client = GitHubClient(token="tok", opener=opener)

        result = client.search("agent observability", max_pages=5, per_page=10)

        self.assertEqual(
            result, [{"full_name": "acme/one"}, {"full_name": "acme/two"}]
        )
        self.assertEqual(len(opener.requests), 2)

    def test_stops_at_max_pages_even_if_next_link_present(self):
        page1 = _FakeResponse(
            200,
            {"items": [{"full_name": "acme/one"}]},
            headers={
                "Link": '<https://api.github.com/search/repositories?q=x&page=2>; rel="next"'
            },
        )
        opener = _QueueOpener([page1])
        client = GitHubClient(token="tok", opener=opener)

        result = client.search("agent observability", max_pages=1, per_page=10)

        self.assertEqual(result, [{"full_name": "acme/one"}])
        self.assertEqual(len(opener.requests), 1)

    def test_stops_when_page_returns_no_items(self):
        page1 = _FakeResponse(
            200,
            {"items": []},
            headers={
                "Link": '<https://api.github.com/search/repositories?q=x&page=2>; rel="next"'
            },
        )
        opener = _QueueOpener([page1])
        client = GitHubClient(token="tok", opener=opener)

        result = client.search("agent observability", max_pages=5, per_page=10)

        self.assertEqual(result, [])
        self.assertEqual(len(opener.requests), 1)

    def test_sends_authorization_header_when_token_provided(self):
        opener = _QueueOpener([_FakeResponse(200, {"items": []})])
        client = GitHubClient(token="secret-token", opener=opener)

        client.search("topic", max_pages=1, per_page=10)

        self.assertEqual(
            opener.requests[0].get_header("Authorization"), "Bearer secret-token"
        )

    def test_uses_github_token_env_var_when_no_token_given(self):
        opener = _QueueOpener([_FakeResponse(200, {"items": []})])
        with patch.dict("os.environ", {"GITHUB_TOKEN": "env-token"}, clear=False):
            client = GitHubClient(opener=opener)
            client.search("topic", max_pages=1, per_page=10)

        self.assertEqual(
            opener.requests[0].get_header("Authorization"), "Bearer env-token"
        )

    def test_omits_authorization_header_when_no_token_available(self):
        opener = _QueueOpener([_FakeResponse(200, {"items": []})])
        with patch.dict("os.environ", {}, clear=True):
            client = GitHubClient(opener=opener)
            client.search("topic", max_pages=1, per_page=10)

        self.assertIsNone(opener.requests[0].get_header("Authorization"))

    def test_passes_configured_timeout_to_opener(self):
        opener = _QueueOpener([_FakeResponse(200, {"items": []})])
        client = GitHubClient(token="tok", opener=opener, timeout=3.5)

        client.search("topic", max_pages=1, per_page=10)

        self.assertEqual(opener.timeouts[0], 3.5)

    def test_builds_query_url_with_topic_and_pagination_params(self):
        opener = _QueueOpener([_FakeResponse(200, {"items": []})])
        client = GitHubClient(token="tok", opener=opener)

        client.search("AI agent observability", max_pages=1, per_page=25)

        url = opener.requests[0].full_url
        self.assertIn("q=AI+agent+observability", url)
        self.assertIn("per_page=25", url)
        self.assertIn("page=1", url)

    def test_rejects_blank_topic(self):
        client = GitHubClient(token="tok", opener=_QueueOpener([]))
        with self.assertRaises(ValueError):
            client.search("   ", max_pages=1, per_page=10)

    def test_rejects_non_positive_max_pages(self):
        client = GitHubClient(token="tok", opener=_QueueOpener([]))
        with self.assertRaises(ValueError):
            client.search("topic", max_pages=0, per_page=10)

    def test_rejects_out_of_range_per_page(self):
        client = GitHubClient(token="tok", opener=_QueueOpener([]))
        with self.assertRaises(ValueError):
            client.search("topic", max_pages=1, per_page=101)

    def test_raises_authentication_error_on_401(self):
        opener = _QueueOpener(
            [_http_error(401, {"message": "Bad credentials"})]
        )
        client = GitHubClient(token="bad", opener=opener)

        with self.assertRaises(GitHubAuthenticationError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_rate_limit_error_on_403_with_zero_remaining(self):
        opener = _QueueOpener(
            [
                _http_error(
                    403,
                    {"message": "API rate limit exceeded"},
                    headers={
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": "1700000000",
                    },
                )
            ]
        )
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubRateLimitError) as ctx:
            client.search("topic", max_pages=1, per_page=10)

        self.assertEqual(ctx.exception.reset_at, "1700000000")

    def test_raises_rate_limit_error_on_403_with_retry_after(self):
        opener = _QueueOpener(
            [
                _http_error(
                    403,
                    {"message": "secondary rate limit"},
                    headers={"Retry-After": "30"},
                )
            ]
        )
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubRateLimitError) as ctx:
            client.search("topic", max_pages=1, per_page=10)

        self.assertEqual(ctx.exception.retry_after, "30")

    def test_raises_forbidden_error_on_403_without_rate_limit_signal(self):
        opener = _QueueOpener([_http_error(403, {"message": "Forbidden"})])
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubForbiddenError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_not_found_error_on_404(self):
        opener = _QueueOpener([_http_error(404, {"message": "Not Found"})])
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubNotFoundError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_validation_error_on_422(self):
        opener = _QueueOpener(
            [_http_error(422, {"message": "Validation Failed"})]
        )
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubValidationError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_server_error_on_500(self):
        opener = _QueueOpener(
            [_http_error(500, {"message": "Internal Server Error"})]
        )
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubServerError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_generic_http_error_on_unmapped_status(self):
        opener = _QueueOpener([_http_error(418, {"message": "I'm a teapot"})])
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubHTTPError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_connection_error_on_url_error(self):
        opener = _QueueOpener([URLError("Name or service not known")])
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubConnectionError):
            client.search("topic", max_pages=1, per_page=10)

    def test_raises_timeout_error_on_timeout(self):
        opener = _QueueOpener([TimeoutError("timed out")])
        client = GitHubClient(token="tok", opener=opener)

        with self.assertRaises(GitHubTimeoutError):
            client.search("topic", max_pages=1, per_page=10)


if __name__ == "__main__":
    unittest.main()
