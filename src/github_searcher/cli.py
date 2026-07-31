from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path


def anthropic_model(default: str) -> str:
    return os.getenv("ANTHROPIC_MODEL", default)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="github-searcher",
        description="Busca e explica repositorios GitHub relevantes para AI Ops.",
    )
    parser.add_argument("topic", help="Tema de busca")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--max-pages", type=int, default=2)
    parser.add_argument("--per-page", type=int, default=50)
    parser.add_argument("--min-stars", type=int, default=5)
    parser.add_argument("--max-age-days", type=int, default=1095)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument(
        "--provider",
        choices=("openai", "anthropic"),
        default="openai",
        help="Provedor LLM usado nos resumos (padrao: openai)",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--offline-summary",
        action="store_true",
        help="Usa resumo deterministico sem chamar um LLM",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    from .github_client import GitHubClient, GitHubClientError
    from .output import render_json, render_markdown
    from .pipeline import SearchPipeline
    from .summarizer import (
        ClaudeSummarizer,
        ClaudeSummarizerError,
        DEFAULT_MODEL,
        DEFAULT_OPENAI_MODEL,
        DeterministicSummarizer,
        OpenAISummarizer,
        OpenAISummarizerError,
    )

    args = build_parser().parse_args(argv)
    if args.limit < 1 or args.max_pages < 1 or not 1 <= args.per_page <= 100:
        raise SystemExit("limit/max-pages devem ser positivos; per-page deve estar entre 1 e 100")

    github = GitHubClient(token=os.getenv("GITHUB_TOKEN"))
    if args.offline_summary:
        summarizer = DeterministicSummarizer()
    elif args.provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise SystemExit(
                "ANTHROPIC_API_KEY ausente; defina a variavel ou use --offline-summary"
            )
        summarizer = ClaudeSummarizer(
            api_key=api_key, model=anthropic_model(DEFAULT_MODEL)
        )
    else:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise SystemExit(
                "OPENAI_API_KEY ausente; defina a variavel ou use --offline-summary"
            )
        summarizer = OpenAISummarizer(
            api_key=api_key,
            model=os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL),
        )

    try:
        results = SearchPipeline(github=github, summarizer=summarizer).run(
            args.topic,
            limit=args.limit,
            max_pages=args.max_pages,
            per_page=args.per_page,
            min_stars=args.min_stars,
            max_age_days=args.max_age_days,
        )
    except (GitHubClientError, ClaudeSummarizerError, OpenAISummarizerError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    rendered = render_json(args.topic, results) if args.format == "json" else render_markdown(args.topic, results)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    sys.exit(main())
