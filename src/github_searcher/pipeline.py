from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .models import Repository
from .ranking import filter_repositories, rank_repositories


def _normalize_repository(item: Repository | dict[str, Any]) -> Repository:
    if isinstance(item, Repository):
        return item
    return Repository(
        name=item.get("name") or item["full_name"].rsplit("/", 1)[-1],
        full_name=item["full_name"],
        html_url=item["html_url"],
        description=item.get("description"),
        stars=int(item.get("stargazers_count", 0)),
        updated_at=item["updated_at"],
        topics=tuple(item.get("topics") or ()),
        archived=bool(item.get("archived", False)),
        fork=bool(item.get("fork", False)),
        language=item.get("language"),
    )


@dataclass(slots=True)
class SearchPipeline:
    github: Any
    summarizer: Any

    def run(
        self,
        topic: str,
        *,
        limit: int = 10,
        max_pages: int = 2,
        per_page: int = 50,
        min_stars: int = 5,
        max_age_days: int = 1095,
    ) -> list[dict[str, Any]]:
        raw_repositories = self.github.search(
            topic, max_pages=max_pages, per_page=per_page
        )
        repositories = [_normalize_repository(item) for item in raw_repositories]
        candidates = filter_repositories(
            repositories, min_stars=min_stars, max_age_days=max_age_days
        )
        ranked = rank_repositories(candidates, topic=topic, limit=limit)
        return self.summarizer.summarize(topic, ranked)
