# Agente GitHub Searcher

MVP em Python que busca repositorios no GitHub, remove candidatos de baixo sinal,
aplica um ranking explicavel para AI Ops e usa OpenAI ou Claude para criar uma
shortlist em Markdown ou JSON.

## Arquitetura

```text
src/github_searcher/
  cli.py             interface de linha de comando e variaveis de ambiente
  github_client.py   GitHub Search API, paginacao, timeout e erros HTTP
  models.py          modelos imutaveis do dominio
  pipeline.py        composicao busca -> filtro -> ranking -> resumo
  ranking.py         cinco sinais normalizados e score explicavel
  summarizer.py      OpenAI Responses API, Claude API e modo deterministico
  output.py          renderizacao Markdown e JSON
tests/               testes unitarios e de integracao do pipeline
examples/            resultados reais gerados pela CLI
```

O ranking pondera relevancia ao tema (45%), estrelas (15%), atividade recente
(15%), qualidade da descricao (10%) e aderencia ao contexto AI Ops (15%). O
score final vai de 0 a 100 e inclui o detalhamento de cada componente.

## Como rodar

Requer Python 3.11 ou superior. Nao ha dependencia de runtime externa.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -e .

export OPENAI_API_KEY="..."     # obrigatoria no provedor padrao
export GITHUB_TOKEN="..."       # opcional, aumenta o limite da API GitHub

github-searcher "AI agent observability" --limit 10 --output shortlist.md
github-searcher "LLM evaluation tools" --format json --output shortlist.json
```

## Interface local

Com `OPENAI_API_KEY` definida no mesmo terminal:

```bash
PYTHONPATH=src python3 -m github_searcher.web --port 8080
```

Abra `http://127.0.0.1:8080`. Para testar a interface sem consumir a OpenAI:

```bash
PYTHONPATH=src python3 -m github_searcher.web --port 8080 --offline
```

O provedor padrao e OpenAI com `gpt-4.1-mini`. O modelo pode ser trocado com
`OPENAI_MODEL`. Claude continua disponivel explicitamente:

```bash
export ANTHROPIC_API_KEY="..."
github-searcher "AI agent observability" --provider anthropic
```

Para validar busca, filtro, ranking e output sem consumir uma API de LLM:

```bash
github-searcher "AI agent observability" --offline-summary --limit 5
```

Opcoes relevantes: `--max-pages`, `--per-page`, `--min-stars`,
`--max-age-days`, `--format` e `--output`. A API do GitHub aceita no maximo
100 itens por pagina.

## Testes

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Os testes cobrem paginacao, autenticacao, rate limit, timeout, erros HTTP,
filtros, componentes do ranking, parsing e retry de OpenAI/Claude, renderizacao
e o pipeline integrado.
