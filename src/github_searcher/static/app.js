const form = document.querySelector('#search-form');
const statusBox = document.querySelector('#status');
const resultsBox = document.querySelector('#results');
const title = document.querySelector('#result-title');
const count = document.querySelector('#result-count');
const button = form.querySelector('button');

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderResult(item, position) {
  const article = element('article', 'repo');
  const owner = item.name.split('/')[0];
  const avatar = element('img', 'avatar');
  avatar.src = `https://github.com/${encodeURIComponent(owner)}.png?size=96`;
  avatar.alt = '';

  const body = element('div', 'repo-body');
  const top = element('div', 'repo-top');
  const identity = element('div', 'identity');
  identity.append(element('span', 'position', String(position).padStart(2, '0')));
  const link = element('a', 'repo-name', item.name);
  link.href = item.url;
  link.target = '_blank';
  link.rel = 'noreferrer';
  identity.append(link);
  top.append(identity, element('span', 'score', item.score.toFixed(1)));

  body.append(top, element('p', 'summary', item.summary));
  const reason = element('div', 'reason');
  reason.append(element('strong', '', 'Relevância'), element('p', '', item.relevance_reason));
  body.append(reason);

  const factors = element('div', 'factors');
  const labels = {thematic_relevance: 'Tema', stars: 'Estrelas', recency: 'Atividade', description_quality: 'Descrição', ai_ops_adherence: 'AI Ops'};
  Object.entries(item.breakdown).forEach(([key, value]) => {
    if (key === 'total') return;
    const factor = element('div', 'factor');
    factor.append(element('span', '', labels[key] || key), element('b', '', `${Math.round(value.value * 100)}%`));
    factors.append(factor);
  });
  body.append(factors);
  article.append(avatar, body);
  return article;
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const topic = form.topic.value.trim();
  button.disabled = true;
  button.textContent = 'Buscando...';
  statusBox.className = 'status loading';
  statusBox.textContent = 'Consultando GitHub, calculando scores e gerando análises...';
  resultsBox.replaceChildren();
  count.textContent = '';

  try {
    const response = await fetch('/api/search', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({topic, limit: Number(form.limit.value)})
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Falha na busca.');
    title.textContent = data.topic;
    count.textContent = `${data.results.length} selecionados`;
    statusBox.className = 'status hidden';
    data.results.forEach((item, index) => resultsBox.append(renderResult(item, index + 1)));
  } catch (error) {
    title.textContent = 'Busca não concluída';
    statusBox.className = 'status error';
    statusBox.textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = 'Buscar';
  }
});

