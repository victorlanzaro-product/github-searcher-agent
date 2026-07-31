import unittest
from datetime import datetime, timedelta, timezone

from github_searcher.models import RankedRepository, Repository
from github_searcher.ranking import filter_repositories, rank_repositories


def _iso(days_ago):
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def make_repo(**overrides):
    defaults = dict(
        name="agentops",
        full_name="acme/agentops",
        html_url="https://github.com/acme/agentops",
        description="Observability and monitoring for production AI agents.",
        stars=1200,
        updated_at=_iso(2),
        topics=("llmops", "observability", "agents"),
        archived=False,
        fork=False,
        language="Python",
    )
    defaults.update(overrides)
    return Repository(**defaults)


class FilterRepositoriesTests(unittest.TestCase):
    def test_excludes_archived_repositories(self):
        repos = [make_repo(archived=True)]

        self.assertEqual(filter_repositories(repos, min_stars=0, max_age_days=None), [])

    def test_excludes_forks(self):
        repos = [make_repo(fork=True)]

        self.assertEqual(filter_repositories(repos, min_stars=0, max_age_days=None), [])

    def test_excludes_below_min_stars(self):
        repos = [make_repo(stars=10)]

        self.assertEqual(
            filter_repositories(repos, min_stars=100, max_age_days=None), []
        )

    def test_excludes_stale_repositories_by_max_age(self):
        repos = [make_repo(updated_at=_iso(400))]

        self.assertEqual(
            filter_repositories(repos, min_stars=0, max_age_days=30), []
        )

    def test_keeps_repositories_matching_all_filters(self):
        repo = make_repo(stars=500, updated_at=_iso(5))

        result = filter_repositories(repos=[repo], min_stars=100, max_age_days=30)

        self.assertEqual(result, [repo])

    def test_handles_unparseable_updated_at_when_max_age_set(self):
        repos = [make_repo(updated_at="not-a-date")]

        self.assertEqual(
            filter_repositories(repos, min_stars=0, max_age_days=30), []
        )


class RankRepositoriesTests(unittest.TestCase):
    def test_returns_ranked_repository_objects_with_score_and_breakdown(self):
        repos = [make_repo()]

        ranked = rank_repositories(repos, topic="AI agent observability", limit=5)

        self.assertEqual(len(ranked), 1)
        item = ranked[0]
        self.assertIsInstance(item, RankedRepository)
        self.assertIs(item.repository, repos[0])
        self.assertIsInstance(item.score, float)
        self.assertGreater(item.score, 0)
        self.assertIsInstance(item.breakdown, dict)

    def test_breakdown_is_explainable_with_expected_components(self):
        repos = [make_repo()]

        ranked = rank_repositories(repos, topic="AI agent observability", limit=5)

        breakdown = ranked[0].breakdown
        for key in (
            "thematic_relevance",
            "stars",
            "recency",
            "description_quality",
            "ai_ops_adherence",
        ):
            self.assertIn(key, breakdown)
            self.assertIn("value", breakdown[key])
            self.assertIn("weight", breakdown[key])
            self.assertIn("contribution", breakdown[key])
        self.assertIn("total", breakdown)
        self.assertEqual(breakdown["total"], ranked[0].score)

    def test_ranks_topically_relevant_repo_above_unrelated_repo(self):
        relevant = make_repo(
            name="agentops",
            description="Observability and monitoring for production AI agents.",
            topics=("llmops", "observability", "agents"),
        )
        unrelated = make_repo(
            name="pixel-editor",
            full_name="acme/pixel-editor",
            html_url="https://github.com/acme/pixel-editor",
            description="A pixel art editor for retro games.",
            topics=("graphics", "games"),
        )

        ranked = rank_repositories(
            [unrelated, relevant], topic="AI agent observability", limit=5
        )

        self.assertEqual(ranked[0].repository, relevant)

    def test_more_recently_updated_repo_scores_higher_on_recency(self):
        fresh = make_repo(full_name="acme/fresh", updated_at=_iso(1))
        stale = make_repo(full_name="acme/stale", updated_at=_iso(900))

        ranked = rank_repositories([fresh, stale], topic="AI agent observability", limit=5)

        by_name = {item.repository.full_name: item for item in ranked}
        self.assertGreater(
            by_name["acme/fresh"].breakdown["recency"]["value"],
            by_name["acme/stale"].breakdown["recency"]["value"],
        )

    def test_higher_star_count_scores_higher_on_stars(self):
        popular = make_repo(full_name="acme/popular", stars=50000)
        niche = make_repo(full_name="acme/niche", stars=5)

        ranked = rank_repositories([popular, niche], topic="AI agent observability", limit=5)

        by_name = {item.repository.full_name: item for item in ranked}
        self.assertGreater(
            by_name["acme/popular"].breakdown["stars"]["value"],
            by_name["acme/niche"].breakdown["stars"]["value"],
        )

    def test_ai_ops_adherence_rewards_ai_ops_keywords(self):
        ai_ops = make_repo(
            full_name="acme/mlops-suite",
            description="MLOps observability, guardrails and tracing for agents.",
            topics=("mlops", "observability", "guardrails"),
        )
        generic = make_repo(
            full_name="acme/todo-app",
            description="A simple todo list application.",
            topics=("productivity",),
        )

        ranked = rank_repositories([ai_ops, generic], topic="AI agent observability", limit=5)

        by_name = {item.repository.full_name: item for item in ranked}
        self.assertGreater(
            by_name["acme/mlops-suite"].breakdown["ai_ops_adherence"]["value"],
            by_name["acme/todo-app"].breakdown["ai_ops_adherence"]["value"],
        )

    def test_respects_limit(self):
        repos = [
            make_repo(full_name=f"acme/repo-{i}", stars=i * 10) for i in range(10)
        ]

        ranked = rank_repositories(repos, topic="AI agent observability", limit=3)

        self.assertEqual(len(ranked), 3)

    def test_results_sorted_descending_by_score(self):
        repos = [
            make_repo(full_name="acme/a", stars=10),
            make_repo(full_name="acme/b", stars=99999),
            make_repo(full_name="acme/c", stars=500),
        ]

        ranked = rank_repositories(repos, topic="AI agent observability", limit=10)

        scores = [item.score for item in ranked]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_dedicated_evaluation_repo_beats_popular_generic_agent_framework(self):
        dedicated = make_repo(
            name="llm-eval-kit",
            full_name="acme/llm-eval-kit",
            description="Evaluation toolkit and benchmarks for testing LLM quality.",
            topics=("llm-evaluation", "benchmarks"),
            stars=700,
        )
        generic = make_repo(
            name="agent-framework",
            full_name="acme/agent-framework",
            description="Popular agent framework with tools, memory and deployment.",
            topics=("agents", "orchestration"),
            stars=50000,
        )

        ranked = rank_repositories(
            [generic, dedicated], topic="LLM evaluation tools", limit=2
        )

        self.assertEqual(ranked[0].repository, dedicated)


if __name__ == "__main__":
    unittest.main()
