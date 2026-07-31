"""HTTP client for the GitHub repository search API."""

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "https://api.github.com"
_LINK_PATTERN = re.compile(r'<([^>]+)>;\s*rel="([^"]+)"')


class GitHubClientError(Exception):
    """Base exception for GitHubClient errors."""


class GitHubConnectionError(GitHubClientError):
    """Raised when the GitHub API cannot be reached."""


class GitHubTimeoutError(GitHubConnectionError):
    """Raised when a request to the GitHub API times out."""


class GitHubHTTPError(GitHubClientError):
    """Raised for GitHub API responses with an unmapped error status."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


class GitHubAuthenticationError(GitHubHTTPError):
    """Raised on HTTP 401 (invalid or missing credentials)."""


class GitHubForbiddenError(GitHubHTTPError):
    """Raised on HTTP 403 that is not a rate limit."""


class GitHubRateLimitError(GitHubHTTPError):
    """Raised when GitHub reports a primary or secondary rate limit."""

    def __init__(self, message, retry_after=None, reset_at=None, status_code=403):
        super().__init__(message, status_code=status_code)
        self.retry_after = retry_after
        self.reset_at = reset_at


class GitHubNotFoundError(GitHubHTTPError):
    """Raised on HTTP 404."""


class GitHubValidationError(GitHubHTTPError):
    """Raised on HTTP 422 (invalid search query, etc.)."""


class GitHubServerError(GitHubHTTPError):
    """Raised on HTTP 5xx."""


class GitHubClient:
    """Thin stdlib-only client for GitHub's repository search endpoint."""

    def __init__(self, token=None, base_url=DEFAULT_BASE_URL, timeout=10.0, opener=None):
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    def search(self, topic, max_pages=1, per_page=30):
        if not topic or not topic.strip():
            raise ValueError("topic must not be empty")
        if max_pages < 1:
            raise ValueError("max_pages must be >= 1")
        if not 1 <= per_page <= 100:
            raise ValueError("per_page must be between 1 and 100")

        items = []
        page = 1
        while page <= max_pages:
            url = self._build_url(topic, page, per_page)
            request = self._build_request(url)
            body, headers = self._perform_request(request)
            page_items = body.get("items", [])
            items.extend(page_items)
            if not page_items or not self._has_next_link(headers.get("Link")):
                break
            page += 1
        return items

    def _build_url(self, topic, page, per_page):
        query = urllib.parse.urlencode({"q": topic, "per_page": per_page, "page": page})
        return f"{self.base_url}/search/repositories?{query}"

    def _build_request(self, url):
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "github-searcher/0.1",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return urllib.request.Request(url, headers=headers, method="GET")

    def _perform_request(self, request):
        try:
            with self._opener(request, timeout=self.timeout) as response:
                headers = response.headers
                raw_body = response.read()
        except urllib.error.HTTPError as exc:
            self._raise_for_http_error(exc)
        except TimeoutError as exc:
            raise GitHubTimeoutError(f"GitHub API request timed out: {exc}") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise GitHubTimeoutError(f"GitHub API request timed out: {exc.reason}") from exc
            raise GitHubConnectionError(f"Failed to reach GitHub API: {exc.reason}") from exc

        try:
            body = json.loads(raw_body.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise GitHubClientError("GitHub API returned invalid JSON") from exc
        return body, headers

    def _raise_for_http_error(self, exc):
        status = exc.code
        headers = exc.headers or {}
        try:
            payload = json.loads(exc.read().decode("utf-8"))
            message = payload.get("message", str(exc.reason))
        except (ValueError, AttributeError):
            message = str(exc.reason)

        if status == 401:
            raise GitHubAuthenticationError(message) from exc
        if status in (403, 429):
            retry_after = headers.get("Retry-After")
            remaining = headers.get("X-RateLimit-Remaining")
            if retry_after is not None or remaining == "0":
                raise GitHubRateLimitError(
                    message,
                    retry_after=retry_after,
                    reset_at=headers.get("X-RateLimit-Reset"),
                    status_code=status,
                ) from exc
            raise GitHubForbiddenError(message, status_code=status) from exc
        if status == 404:
            raise GitHubNotFoundError(message, status_code=status) from exc
        if status == 422:
            raise GitHubValidationError(message, status_code=status) from exc
        if 500 <= status < 600:
            raise GitHubServerError(message, status_code=status) from exc
        raise GitHubHTTPError(message, status_code=status) from exc

    @staticmethod
    def _has_next_link(link_header):
        if not link_header:
            return False
        return any(rel == "next" for _url, rel in _LINK_PATTERN.findall(link_header))
