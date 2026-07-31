"""Summarizers that turn ranked repositories into portfolio-ready results."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, List, Optional

from .models import RankedRepository

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-haiku-4-5-20251001"
OPENAI_API_URL = "https://api.openai.com/v1/responses"
DEFAULT_OPENAI_MODEL = "gpt-4.1-mini"

BREAKDOWN_LABELS = {
    "thematic_relevance": "relevancia tematica",
    "stars": "popularidade (estrelas)",
    "recency": "atualizacao recente",
    "description_quality": "qualidade da descricao",
    "ai_ops_adherence": "aderencia a praticas de AI Ops",
}

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class ClaudeSummarizerError(RuntimeError):
    """Raised when the Claude API cannot produce a usable summary."""


class OpenAISummarizerError(RuntimeError):
    """Raised when the OpenAI API cannot produce a usable summary."""


def _base_result(item: RankedRepository, summary: str, relevance_reason: str) -> Dict[str, Any]:
    return {
        "name": item.repository.full_name,
        "url": item.repository.html_url,
        "summary": summary,
        "relevance_reason": relevance_reason,
        "score": item.score,
        "breakdown": item.breakdown,
    }


def _top_breakdown_keys(breakdown: Dict[str, Any], limit: int = 2) -> List[str]:
    factors = [key for key in breakdown if key != "total"]
    factors.sort(key=lambda key: breakdown[key]["contribution"], reverse=True)
    return factors[:limit]


class DeterministicSummarizer:
    """Offline, fully deterministic summarizer used as a default/fallback and in tests."""

    def summarize(self, topic: str, repos: List[RankedRepository]) -> List[Dict[str, Any]]:
        return [self._summarize_one(topic, item) for item in repos]

    def _summarize_one(self, topic: str, item: RankedRepository) -> Dict[str, Any]:
        repo = item.repository
        if repo.description:
            summary = f"{repo.full_name}: {repo.description}"
        else:
            summary = f"{repo.full_name} nao possui descricao publica disponivel."

        top_keys = _top_breakdown_keys(item.breakdown)
        labels = [BREAKDOWN_LABELS.get(key, key) for key in top_keys]
        keys_repr = ", ".join(f"{label} ({key})" for label, key in zip(labels, top_keys))
        technical_context = ", ".join(repo.topics[:3]) or repo.language or "sem topicos informados"
        relevance_reason = (
            f"{repo.full_name} e relevante para '{topic}' pelo contexto tecnico "
            f"[{technical_context}] e principalmente por: {keys_repr} "
            f"(score total {item.score:.2f})."
        )

        return _base_result(item, summary, relevance_reason)


Transport = Callable[[str, str, Dict[str, Any], float], str]


def _repository_prompt(topic: str, repos: List[RankedRepository]) -> str:
    repo_lines = []
    for position, item in enumerate(repos, start=1):
        repo = item.repository
        repo_lines.append(
            f"{position}. {repo.full_name} ({repo.html_url})\n"
            f"   Estrelas: {repo.stars}; Linguagem: {repo.language}; "
            f"Topicos: {', '.join(repo.topics)}\n"
            f"   Descricao: {repo.description or 'sem descricao'}\n"
            f"   Score: {item.score:.2f}"
        )
    return (
        f"Para o tema '{topic}', analise os {len(repos)} repositorios abaixo:\n\n"
        + "\n".join(repo_lines)
        + "\n\nRetorne somente um array JSON com exatamente "
        f"{len(repos)} objetos na mesma ordem. Cada objeto deve conter "
        '"summary" (resumo tecnico curto e especifico) e "relevance_reason" '
        "(motivo concreto de relevancia para o tema)."
    )


class OpenAISummarizer:
    """Summarizer backed by the OpenAI Responses API."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_OPENAI_MODEL,
        max_retries: int = 2,
        timeout: float = 30.0,
        transport: Optional[Transport] = None,
        api_url: str = OPENAI_API_URL,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self.timeout = timeout
        self.api_url = api_url
        self._transport = transport or self._http_transport

    def summarize(self, topic: str, repos: List[RankedRepository]) -> List[Dict[str, Any]]:
        if not repos:
            return []
        payload = {
            "model": self.model,
            "input": _repository_prompt(topic, repos),
        }
        last_error: Optional[Exception] = None
        for _ in range(self.max_retries + 1):
            try:
                raw = self._transport(self.api_url, self.api_key, payload, self.timeout)
                generated = self._parse_items(raw, len(repos))
                return [
                    _base_result(item, entry["summary"], entry["relevance_reason"])
                    for item, entry in zip(repos, generated)
                ]
            except Exception as exc:  # noqa: BLE001 - retried and wrapped below
                last_error = exc
        raise OpenAISummarizerError(
            f"Falha ao obter resumo da OpenAI apos {self.max_retries + 1} tentativa(s): {last_error}"
        ) from last_error

    @staticmethod
    def _parse_items(raw_response: str, expected_count: int) -> List[Dict[str, str]]:
        try:
            response = json.loads(raw_response)
            text = next(
                content["text"]
                for output in response["output"]
                if output.get("type") == "message"
                for content in output.get("content", [])
                if content.get("type") == "output_text"
            )
            fence = _JSON_FENCE_RE.search(text)
            items = json.loads(fence.group(1) if fence else text.strip())
        except (json.JSONDecodeError, KeyError, StopIteration, TypeError) as exc:
            raise OpenAISummarizerError(f"Resposta OpenAI em formato inesperado: {exc}") from exc
        if not isinstance(items, list) or len(items) != expected_count:
            raise OpenAISummarizerError(
                f"Esperado array JSON com {expected_count} item(ns), recebido: {items!r}"
            )
        for entry in items:
            if not isinstance(entry, dict) or not all(
                isinstance(entry.get(key), str) and entry[key].strip()
                for key in ("summary", "relevance_reason")
            ):
                raise OpenAISummarizerError(f"Item de resposta invalido: {entry!r}")
        return items

    @staticmethod
    def _http_transport(url: str, api_key: str, payload: Dict[str, Any], timeout: float) -> str:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "authorization": f"Bearer {api_key}",
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            raise OpenAISummarizerError(f"HTTP {exc.code} da API OpenAI: {body}") from exc
        except urllib.error.URLError as exc:
            raise OpenAISummarizerError(f"Erro de conexao com a API OpenAI: {exc}") from exc


class ClaudeSummarizer:
    """Summarizer backed by the Anthropic Messages HTTP API."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        max_retries: int = 2,
        timeout: float = 30.0,
        transport: Optional[Transport] = None,
        api_url: str = ANTHROPIC_API_URL,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.max_retries = max_retries
        self.timeout = timeout
        self.api_url = api_url
        self._transport = transport or self._http_transport

    def summarize(self, topic: str, repos: List[RankedRepository]) -> List[Dict[str, Any]]:
        if not repos:
            return []

        payload = self._build_payload(topic, repos)

        last_error: Optional[Exception] = None
        for _ in range(self.max_retries + 1):
            try:
                raw_response = self._transport(self.api_url, self.api_key, payload, self.timeout)
                items = self._parse_items(raw_response, expected_count=len(repos))
                return [
                    _base_result(item, entry["summary"], entry["relevance_reason"])
                    for item, entry in zip(repos, items)
                ]
            except Exception as exc:  # noqa: BLE001 - collected for the final error message
                last_error = exc
                continue

        raise ClaudeSummarizerError(
            f"Falha ao obter resumo do Claude apos {self.max_retries + 1} tentativa(s): {last_error}"
        ) from last_error

    def _build_payload(self, topic: str, repos: List[RankedRepository]) -> Dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": 2048,
            "messages": [{"role": "user", "content": _repository_prompt(topic, repos)}],
        }

    def _parse_items(self, raw_response: str, *, expected_count: int) -> List[Dict[str, str]]:
        try:
            envelope = json.loads(raw_response)
            text = envelope["content"][0]["text"]
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise ClaudeSummarizerError(f"Resposta da API em formato inesperado: {exc}") from exc

        json_text = self._extract_json_text(text)

        try:
            items = json.loads(json_text)
        except json.JSONDecodeError as exc:
            raise ClaudeSummarizerError(f"Nao foi possivel decodificar JSON do modelo: {exc}") from exc

        if not isinstance(items, list) or len(items) != expected_count:
            raise ClaudeSummarizerError(
                f"Esperado array JSON com {expected_count} item(ns), recebido: {items!r}"
            )

        for entry in items:
            if not isinstance(entry, dict) or "summary" not in entry or "relevance_reason" not in entry:
                raise ClaudeSummarizerError(f"Item de resposta invalido: {entry!r}")

        return items

    @staticmethod
    def _extract_json_text(text: str) -> str:
        fence_match = _JSON_FENCE_RE.search(text)
        if fence_match:
            return fence_match.group(1)
        return text.strip()

    @staticmethod
    def _http_transport(url: str, api_key: str, payload: Dict[str, Any], timeout: float) -> str:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "x-api-key": api_key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "ignore")
            raise ClaudeSummarizerError(f"HTTP {exc.code} da API Anthropic: {body}") from exc
        except urllib.error.URLError as exc:
            raise ClaudeSummarizerError(f"Erro de conexao com a API Anthropic: {exc}") from exc
