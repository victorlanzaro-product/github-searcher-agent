# Arquitetura do MVP

`SearchPipeline` e o unico orquestrador. Ele recebe um cliente GitHub e um
sumarizador por injecao, o que mantem rede e LLM substituiveis nos testes.

1. `GitHubClient.search` consulta `/search/repositories`, segue o cabecalho
   `Link` enquanto houver `rel="next"` e respeita `max_pages`.
2. `pipeline` converte o JSON externo em `Repository`.
3. `filter_repositories` remove forks, arquivados, projetos abaixo do minimo de
   estrelas e projetos sem atividade dentro da janela configurada.
4. `rank_repositories` calcula cinco sinais normalizados e devolve
   `RankedRepository` com score e breakdown.
5. `OpenAISummarizer` usa a Responses API por padrao. `ClaudeSummarizer` permanece
   como provedor alternativo. O programa preserva localmente nome, URL e score
   para o LLM nao alterar fatos.
6. `output` serializa a shortlist em Markdown ou JSON.

Erros de GitHub sao tipados por autenticacao, rate limit, permissao, validacao,
servidor, conexao e timeout. Os sumarizadores validam JSON, quantidade de itens
e campos antes de aceitar a resposta, com retries limitados.
