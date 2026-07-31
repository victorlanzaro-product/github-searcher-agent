"""Filtering and explainable ranking for GitHub repository search results."""

import math
import re
from datetime import datetime, timezone
from typing import Iterable, List, Optional

from .models import RankedRepository, Repository

AI_OPS_KEYWORDS = frozenset(
    {
        "mlops",
        "llmops",
        "aiops",
        "agent",
        "agents",
        "agentic",
        "observability",
        "monitoring",
        "evaluation",
        "eval",
        "evals",
        "guardrails",
        "prompt",
        "prompting",
        "inference",
        "serving",
        "orchestration",
        "pipeline",
        "rag",
        "vector",
        "embeddings",
        "finetuning",
        "deployment",
        "governance",
        "safety",
        "tracing",
        "telemetry",
    }
)

WEIGHTS = {
    "thematic_relevance": 0.45,
    "stars": 0.15,
    "recency": 0.15,
    "description_quality": 0.10,
    "ai_ops_adherence": 0.15,
}

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_TOKEN_ALIASES = {
    "eval": "evaluation",
    "evals": "evaluation",
    "evaluations": "evaluation",
    "toolkit": "tools",
    "toolkits": "tools",
}


def _tokenize(text: Optional[str]) -> set:
    return {
        _TOKEN_ALIASES.get(token, token)
        for token in _TOKEN_RE.findall((text or "").lower())
    }


def _parse_updated_at(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError, AttributeError):
        return None


def _age_in_days(updated_at: str, now: datetime) -> Optional[int]:
    parsed = _parse_updated_at(updated_at)
    if parsed is None:
        return None
    return max((now - parsed).days, 0)


def filter_repositories(
    repos: Iterable[Repository],
    min_stars: int = 0,
    max_age_days: Optional[int] = None,
) -> List[Repository]:
    """Keep non-archived, non-fork repositories meeting star and freshness thresholds."""
    now = datetime.now(timezone.utc)
    filtered = []
    for repo in repos:
        if repo.archived or repo.fork:
            continue
        if repo.stars < min_stars:
            continue
        if max_age_days is not None:
            age = _age_in_days(repo.updated_at, now)
            if age is None or age > max_age_days:
                continue
        filtered.append(repo)
    return filtered


def _repo_haystack(repo: Repository) -> set:
    return _tokenize(repo.name) | _tokenize(repo.description) | {
        topic.lower() for topic in repo.topics
    }


def _thematic_relevance(repo: Repository, topic_tokens: set) -> float:
    if not topic_tokens:
        return 0.0
    matches = len(topic_tokens & _repo_haystack(repo))
    return min(matches / len(topic_tokens), 1.0)


def _stars_score(stars: int) -> float:
    return min(math.log10(max(stars, 0) + 1) / 6.0, 1.0)


def _recency_score(updated_at: str, now: datetime) -> float:
    age = _age_in_days(updated_at, now)
    if age is None:
        return 0.0
    return math.exp(-age / 180.0)


def _description_quality(description: Optional[str]) -> float:
    if not description:
        return 0.0
    words = len(description.split())
    return min(words / 20.0, 1.0)


def _ai_ops_adherence(repo: Repository) -> float:
    matches = len(_repo_haystack(repo) & AI_OPS_KEYWORDS)
    return min(matches / 3.0, 1.0)


def rank_repositories(
    repos: Iterable[Repository],
    topic: str,
    limit: Optional[int] = None,
) -> List[RankedRepository]:
    """Score repositories against `topic` with an explainable weighted breakdown."""
    now = datetime.now(timezone.utc)
    topic_tokens = _tokenize(topic)

    ranked = []
    for repo in repos:
        components = {
            "thematic_relevance": _thematic_relevance(repo, topic_tokens),
            "stars": _stars_score(repo.stars),
            "recency": _recency_score(repo.updated_at, now),
            "description_quality": _description_quality(repo.description),
            "ai_ops_adherence": _ai_ops_adherence(repo),
        }

        breakdown = {}
        total = 0.0
        for key, value in components.items():
            weight = WEIGHTS[key]
            contribution = value * weight
            breakdown[key] = {
                "value": round(value, 4),
                "weight": weight,
                "contribution": round(contribution, 4),
            }
            total += contribution

        total = round(total * 100, 2)
        breakdown["total"] = total
        ranked.append(RankedRepository(repository=repo, score=total, breakdown=breakdown))

    ranked.sort(key=lambda item: item.score, reverse=True)
    return ranked[:limit] if limit is not None else ranked
