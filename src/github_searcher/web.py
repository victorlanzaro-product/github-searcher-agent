from __future__ import annotations

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .github_client import GitHubClient, GitHubClientError
from .pipeline import SearchPipeline
from .summarizer import (
    DEFAULT_OPENAI_MODEL,
    DeterministicSummarizer,
    OpenAISummarizer,
    OpenAISummarizerError,
)

STATIC_DIR = Path(__file__).with_name("static")


def validate_search_request(payload: dict[str, Any]) -> tuple[str, int]:
    topic = str(payload.get("topic", "")).strip()
    if not topic:
        raise ValueError("Informe um tema de busca.")
    limit = payload.get("limit", 5)
    if not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError("O limite deve estar entre 1 e 20.")
    return topic, limit


def _pipeline(offline: bool) -> SearchPipeline:
    if offline:
        summarizer = DeterministicSummarizer()
    else:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY nao esta configurada neste terminal.")
        summarizer = OpenAISummarizer(
            api_key=api_key,
            model=os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
        )
    return SearchPipeline(
        github=GitHubClient(token=os.getenv("GITHUB_TOKEN")),
        summarizer=summarizer,
    )


def make_handler(offline: bool = False) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            paths = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/styles.css": ("styles.css", "text/css; charset=utf-8"),
            }
            asset = paths.get(self.path)
            if not asset:
                self.send_error(404)
                return
            data = (STATIC_DIR / asset[0]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", asset[1])
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:
            if self.path != "/api/search":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(size))
                topic, limit = validate_search_request(payload)
                results = _pipeline(offline).run(topic, limit=limit)
                self._json(200, {"topic": topic, "results": results})
            except (ValueError, json.JSONDecodeError) as exc:
                self._json(400, {"error": str(exc)})
            except (GitHubClientError, OpenAISummarizerError) as exc:
                self._json(502, {"error": str(exc)})

        def _json(self, status: int, payload: dict[str, Any]) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Interface local do GitHub Searcher")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(args.offline))
    print(f"GitHub Searcher: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

