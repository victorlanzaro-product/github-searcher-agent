import unittest

from github_searcher.models import Repository
from github_searcher.pipeline import SearchPipeline


class FakeGitHub:
    def search(self, topic, *, max_pages, per_page):
        self.call = (topic, max_pages, per_page)
        return [
            Repository(
                name="agentops",
                full_name="acme/agentops",
                html_url="https://github.com/acme/agentops",
                description="Observability for production AI agents",
                stars=1200,
                updated_at="2026-07-30T00:00:00Z",
                topics=("llmops", "observability"),
                archived=False,
                fork=False,
                language="Python",
            )
        ]


class FakeSummarizer:
    def summarize(self, topic, repos):
        return [
            {
                "name": item.repository.full_name,
                "url": item.repository.html_url,
                "description": "Monitora agentes em producao.",
                "relevance_reason": "Combina observabilidade e LLMOps.",
                "score": item.score,
                "score_breakdown": item.breakdown,
            }
            for item in repos
        ]


class PipelineTests(unittest.TestCase):
    def test_runs_search_filter_rank_and_summary(self):
        github = FakeGitHub()
        pipeline = SearchPipeline(github=github, summarizer=FakeSummarizer())

        result = pipeline.run("AI agent observability", limit=5, max_pages=2)

        self.assertEqual(github.call, ("AI agent observability", 2, 50))
        self.assertEqual(result[0]["name"], "acme/agentops")
        self.assertGreater(result[0]["score"], 0)

    def test_normalizes_github_api_items_before_ranking(self):
        class RawGitHub:
            def search(self, topic, *, max_pages, per_page):
                return [
                    {
                        "name": "phoenix",
                        "full_name": "acme/phoenix",
                        "html_url": "https://github.com/acme/phoenix",
                        "description": "Tracing and evaluation for LLM agents",
                        "stargazers_count": 400,
                        "updated_at": "2026-07-30T00:00:00Z",
                        "topics": ["llmops", "tracing"],
                        "archived": False,
                        "fork": False,
                        "language": "Python",
                    }
                ]

        result = SearchPipeline(
            github=RawGitHub(), summarizer=FakeSummarizer()
        ).run("LLM tracing")

        self.assertEqual(result[0]["name"], "acme/phoenix")


if __name__ == "__main__":
    unittest.main()
