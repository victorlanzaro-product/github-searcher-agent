"""Data models shared by the GitHub Searcher ranking pipeline."""

from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Repository:
    name: str
    full_name: str
    html_url: str
    description: Optional[str]
    stars: int
    updated_at: str
    topics: Tuple[str, ...] = ()
    archived: bool = False
    fork: bool = False
    language: Optional[str] = None


@dataclass(frozen=True)
class RankedRepository:
    repository: Repository
    score: float
    breakdown: Dict[str, object]
