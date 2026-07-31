"""Rendering of summarized results as Markdown or JSON portfolios."""

from __future__ import annotations

import json
from typing import Any, Dict, List

BREAKDOWN_LABELS = {
    "thematic_relevance": "Relevancia tematica",
    "stars": "Estrelas",
    "recency": "Atualidade",
    "description_quality": "Qualidade da descricao",
    "ai_ops_adherence": "Aderencia a AI Ops",
}


def _escape_markdown_cell(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _render_breakdown_table(breakdown: Dict[str, Any]) -> str:
    lines = [
        "| Fator | Valor | Peso | Contribuicao |",
        "| --- | --- | --- | --- |",
    ]
    for key, data in breakdown.items():
        if key == "total":
            continue
        label = BREAKDOWN_LABELS.get(key, key)
        lines.append(
            f"| {_escape_markdown_cell(label)} ({key}) "
            f"| {data['value']:.2f} | {data['weight']:.2f} | {data['contribution']:.2f} |"
        )
    return "\n".join(lines)


def render_markdown(topic: str, results: List[Dict[str, Any]]) -> str:
    lines = [f"# Portfolio: {topic}", ""]

    if not results:
        lines.append("Nenhum repositorio relevante encontrado para este tema.")
        return "\n".join(lines)

    lines.append(f"_{len(results)} repositorio(s) encontrado(s)._")
    lines.append("")

    for position, result in enumerate(results, start=1):
        lines.append(f"## {position}. {result['name']}")
        lines.append(f"- **URL:** {result['url']}")
        lines.append(f"- **Score:** {result['score']:.2f}")
        lines.append("")
        lines.append(_escape_markdown_cell(result["summary"]))
        lines.append("")
        lines.append(f"**Por que e relevante:** {_escape_markdown_cell(result['relevance_reason'])}")
        lines.append("")
        lines.append(_render_breakdown_table(result["breakdown"]))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_json(topic: str, results: List[Dict[str, Any]]) -> str:
    payload = {
        "topic": topic,
        "generated_count": len(results),
        "results": results,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
