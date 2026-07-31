import json
import unittest

from github_searcher.output import render_json, render_markdown


def make_result(**overrides):
    result = {
        "name": "acme/agentops",
        "url": "https://github.com/acme/agentops",
        "summary": "Observabilidade para agentes de IA em producao.",
        "relevance_reason": "Combina observabilidade e LLMOps.",
        "score": 0.77,
        "breakdown": {
            "thematic_relevance": {"value": 0.9, "weight": 0.4, "contribution": 0.36},
            "stars": {"value": 0.8, "weight": 0.2, "contribution": 0.16},
            "recency": {"value": 0.7, "weight": 0.2, "contribution": 0.14},
            "description_quality": {"value": 0.6, "weight": 0.1, "contribution": 0.06},
            "ai_ops_adherence": {"value": 0.5, "weight": 0.1, "contribution": 0.05},
            "total": 0.77,
        },
    }
    result.update(overrides)
    return result


class RenderMarkdownTests(unittest.TestCase):
    def test_includes_topic_heading(self):
        markdown = render_markdown("AI agent observability", [make_result()])

        self.assertIn("AI agent observability", markdown)

    def test_includes_repo_name_url_summary_and_reason(self):
        result = make_result()

        markdown = render_markdown("AI agent observability", [result])

        self.assertIn(result["name"], markdown)
        self.assertIn(result["url"], markdown)
        self.assertIn(result["summary"], markdown)
        self.assertIn(result["relevance_reason"], markdown)

    def test_includes_score_and_breakdown_factors(self):
        result = make_result()

        markdown = render_markdown("AI agent observability", [result])

        self.assertIn("0.77", markdown)
        for key in result["breakdown"]:
            if key == "total":
                continue
            self.assertIn(key, markdown)

    def test_multiple_results_all_present_and_ordered(self):
        first = make_result(name="acme/agentops", score=0.9)
        second = make_result(name="acme/other", url="https://github.com/acme/other", score=0.5)

        markdown = render_markdown("AI agent observability", [first, second])

        self.assertLess(markdown.index("acme/agentops"), markdown.index("acme/other"))

    def test_empty_results_does_not_crash_and_says_so(self):
        markdown = render_markdown("AI agent observability", [])

        self.assertIn("AI agent observability", markdown)
        self.assertTrue(len(markdown) > 0)

    def test_pipe_characters_in_summary_do_not_break_table_row(self):
        result = make_result(summary="Suporta A | B pipelines.")

        markdown = render_markdown("AI agent observability", [result])

        self.assertNotIn("A | B pipelines", markdown)
        self.assertIn("A \\| B pipelines", markdown)


class RenderJsonTests(unittest.TestCase):
    def test_returns_valid_json_with_topic_and_results(self):
        result = make_result()

        rendered = render_json("AI agent observability", [result])
        parsed = json.loads(rendered)

        self.assertEqual(parsed["topic"], "AI agent observability")
        self.assertEqual(parsed["results"], [result])

    def test_empty_results_round_trips(self):
        rendered = render_json("AI agent observability", [])
        parsed = json.loads(rendered)

        self.assertEqual(parsed["topic"], "AI agent observability")
        self.assertEqual(parsed["results"], [])

    def test_preserves_score_and_breakdown_types(self):
        result = make_result()

        rendered = render_json("AI agent observability", [result])
        parsed = json.loads(rendered)

        self.assertEqual(parsed["results"][0]["score"], result["score"])
        self.assertEqual(parsed["results"][0]["breakdown"], result["breakdown"])


if __name__ == "__main__":
    unittest.main()
