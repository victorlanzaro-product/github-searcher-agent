import json
import unittest

from github_searcher.models import RankedRepository, Repository
from github_searcher.summarizer import (
    ClaudeSummarizerError,
    ClaudeSummarizer,
    DeterministicSummarizer,
    OpenAISummarizer,
    OpenAISummarizerError,
)


def make_ranked(**overrides):
    repo_defaults = dict(
        name="agentops",
        full_name="acme/agentops",
        html_url="https://github.com/acme/agentops",
        description="Observability and monitoring for production AI agents.",
        stars=1200,
        updated_at="2026-07-30T00:00:00Z",
        topics=("llmops", "observability", "agents"),
        archived=False,
        fork=False,
        language="Python",
    )
    repo_overrides = {k: v for k, v in overrides.items() if k in repo_defaults}
    repo_defaults.update(repo_overrides)
    repository = Repository(**repo_defaults)

    breakdown = overrides.get(
        "breakdown",
        {
            "thematic_relevance": {"value": 0.9, "weight": 0.4, "contribution": 0.36},
            "stars": {"value": 0.8, "weight": 0.2, "contribution": 0.16},
            "recency": {"value": 0.7, "weight": 0.2, "contribution": 0.14},
            "description_quality": {"value": 0.6, "weight": 0.1, "contribution": 0.06},
            "ai_ops_adherence": {"value": 0.5, "weight": 0.1, "contribution": 0.05},
            "total": 0.77,
        },
    )
    score = overrides.get("score", breakdown["total"])
    return RankedRepository(repository=repository, score=score, breakdown=breakdown)


class DeterministicSummarizerTests(unittest.TestCase):
    def test_returns_one_result_per_repo(self):
        ranked = [make_ranked(), make_ranked(full_name="acme/other", name="other")]

        results = DeterministicSummarizer().summarize("AI agent observability", ranked)

        self.assertEqual(len(results), 2)

    def test_preserves_score_and_breakdown(self):
        item = make_ranked()

        [result] = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertEqual(result["score"], item.score)
        self.assertEqual(result["breakdown"], item.breakdown)

    def test_produces_summary_and_relevance_reason(self):
        item = make_ranked()

        [result] = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertIn("summary", result)
        self.assertIn("relevance_reason", result)
        self.assertTrue(result["summary"])
        self.assertTrue(result["relevance_reason"])
        self.assertIn(item.repository.description, result["summary"])

    def test_relevance_reason_cites_top_breakdown_factor(self):
        item = make_ranked()

        [result] = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertIn("thematic_relevance", result["relevance_reason"])

    def test_relevance_reason_is_specific_to_repository(self):
        first = make_ranked()
        second = make_ranked(
            name="evalkit",
            full_name="acme/evalkit",
            description="Benchmarks for LLM evaluation.",
            topics=("evaluation", "benchmarks"),
        )

        results = DeterministicSummarizer().summarize(
            "LLM evaluation tools", [first, second]
        )

        self.assertIn(first.repository.full_name, results[0]["relevance_reason"])
        self.assertIn(second.repository.full_name, results[1]["relevance_reason"])
        self.assertNotEqual(
            results[0]["relevance_reason"], results[1]["relevance_reason"]
        )

    def test_handles_missing_description(self):
        item = make_ranked(description=None)

        [result] = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertTrue(result["summary"])
        self.assertIn(item.repository.full_name, result["summary"])

    def test_includes_name_and_url(self):
        item = make_ranked()

        [result] = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertEqual(result["name"], item.repository.full_name)
        self.assertEqual(result["url"], item.repository.html_url)

    def test_empty_repos_returns_empty_list(self):
        self.assertEqual(DeterministicSummarizer().summarize("topic", []), [])

    def test_is_deterministic_across_calls(self):
        item = make_ranked()

        first = DeterministicSummarizer().summarize("AI agent observability", [item])
        second = DeterministicSummarizer().summarize("AI agent observability", [item])

        self.assertEqual(first, second)


class _FakeTransport:
    def __init__(self, responses=None, error=None, error_count=0):
        self.responses = list(responses or [])
        self.error = error
        self.error_count = error_count
        self.calls = []

    def __call__(self, url, api_key, payload, timeout):
        self.calls.append((url, api_key, payload, timeout))
        if self.error_count > 0:
            self.error_count -= 1
            raise self.error
        return self.responses.pop(0)


def _envelope(text):
    return json.dumps({"content": [{"type": "text", "text": text}]})


class ClaudeSummarizerTests(unittest.TestCase):
    def test_empty_repos_returns_empty_list_without_calling_transport(self):
        transport = _FakeTransport()
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport)

        result = summarizer.summarize("topic", [])

        self.assertEqual(result, [])
        self.assertEqual(transport.calls, [])

    def test_sends_topic_and_api_key_to_transport(self):
        item = make_ranked()
        payload_items = [{"summary": "Resumo.", "relevance_reason": "Motivo."}]
        transport = _FakeTransport(responses=[_envelope(json.dumps(payload_items))])
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport)

        summarizer.summarize("AI agent observability", [item])

        [(url, api_key, payload, timeout)] = transport.calls
        self.assertEqual(api_key, "sk-test")
        self.assertIn("AI agent observability", json.dumps(payload))
        self.assertIn(item.repository.full_name, json.dumps(payload))

    def test_parses_successful_response_and_preserves_score_breakdown(self):
        item = make_ranked()
        payload_items = [
            {"summary": "Plataforma de observabilidade para agentes.", "relevance_reason": "Foca em LLMOps."}
        ]
        transport = _FakeTransport(responses=[_envelope(json.dumps(payload_items))])
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport)

        [result] = summarizer.summarize("AI agent observability", [item])

        self.assertEqual(result["score"], item.score)
        self.assertEqual(result["breakdown"], item.breakdown)
        self.assertEqual(result["summary"], "Plataforma de observabilidade para agentes.")
        self.assertEqual(result["relevance_reason"], "Foca em LLMOps.")
        self.assertEqual(result["name"], item.repository.full_name)
        self.assertEqual(result["url"], item.repository.html_url)

    def test_parses_response_wrapped_in_markdown_code_fence(self):
        item = make_ranked()
        payload_items = [{"summary": "Resumo.", "relevance_reason": "Motivo."}]
        fenced = "```json\n" + json.dumps(payload_items) + "\n```"
        transport = _FakeTransport(responses=[_envelope(fenced)])
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport)

        [result] = summarizer.summarize("AI agent observability", [item])

        self.assertEqual(result["summary"], "Resumo.")

    def test_retries_on_transport_error_then_succeeds(self):
        item = make_ranked()
        payload_items = [{"summary": "Resumo.", "relevance_reason": "Motivo."}]
        transport = _FakeTransport(
            responses=[_envelope(json.dumps(payload_items))],
            error=ConnectionError("boom"),
            error_count=1,
        )
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport, max_retries=2)

        [result] = summarizer.summarize("AI agent observability", [item])

        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(result["summary"], "Resumo.")

    def test_raises_after_exhausting_retries_on_persistent_transport_error(self):
        transport = _FakeTransport(error=ConnectionError("boom"), error_count=99)
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport, max_retries=2)

        with self.assertRaises(ClaudeSummarizerError):
            summarizer.summarize("AI agent observability", [make_ranked()])

        self.assertEqual(len(transport.calls), 3)

    def test_raises_on_malformed_json_after_retries(self):
        transport = _FakeTransport(responses=[_envelope("not json at all")] * 10)
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport, max_retries=1)

        with self.assertRaises(ClaudeSummarizerError):
            summarizer.summarize("AI agent observability", [make_ranked()])

        self.assertEqual(len(transport.calls), 2)

    def test_raises_on_item_count_mismatch(self):
        transport = _FakeTransport(responses=[_envelope(json.dumps([]))] * 5)
        summarizer = ClaudeSummarizer(api_key="sk-test", transport=transport, max_retries=0)

        with self.assertRaises(ClaudeSummarizerError):
            summarizer.summarize("AI agent observability", [make_ranked()])


def _openai_envelope(text):
    return json.dumps(
        {
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": text}],
                }
            ]
        }
    )


class OpenAISummarizerTests(unittest.TestCase):
    def test_sends_responses_api_payload_and_preserves_local_facts(self):
        item = make_ranked()
        generated = [{"summary": "Resumo OpenAI.", "relevance_reason": "Motivo especifico."}]
        transport = _FakeTransport(responses=[_openai_envelope(json.dumps(generated))])
        summarizer = OpenAISummarizer(api_key="sk-test", transport=transport)

        [result] = summarizer.summarize("AI agent observability", [item])

        [(url, api_key, payload, timeout)] = transport.calls
        self.assertTrue(url.endswith("/v1/responses"))
        self.assertEqual(api_key, "sk-test")
        self.assertEqual(payload["model"], "gpt-4.1-mini")
        self.assertNotIn("reasoning", payload)
        self.assertIn(item.repository.full_name, payload["input"])
        self.assertEqual(result["name"], item.repository.full_name)
        self.assertEqual(result["score"], item.score)
        self.assertEqual(result["summary"], "Resumo OpenAI.")

    def test_retries_malformed_response_then_raises_typed_error(self):
        transport = _FakeTransport(responses=[json.dumps({"output": []})] * 2)
        summarizer = OpenAISummarizer(
            api_key="sk-test", transport=transport, max_retries=1
        )

        with self.assertRaises(OpenAISummarizerError):
            summarizer.summarize("topic", [make_ranked()])

        self.assertEqual(len(transport.calls), 2)

    def test_empty_repositories_skip_api_call(self):
        transport = _FakeTransport()

        self.assertEqual(
            OpenAISummarizer(api_key="sk-test", transport=transport).summarize(
                "topic", []
            ),
            [],
        )
        self.assertEqual(transport.calls, [])


if __name__ == "__main__":
    unittest.main()
