import { AGENTS, filterPlugins, formatStars, installCommands } from './model.js';

const store = JSON.parse(document.getElementById('store').textContent);
const byId = (id) => document.getElementById(id);
const el = (tag, className, text) => Object.assign(document.createElement(tag), { className: className ?? '', textContent: text ?? '' });
let category = '';

function copyButton(text) {
  const button = el('button', 'copy', '복사');
  button.type = 'button';
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = '복사했습니다';
      button.classList.add('is-copied');
    } catch {
      button.textContent = '직접 골라 복사해 주세요';
    }
    setTimeout(() => {
      button.textContent = '복사';
      button.classList.remove('is-copied');
    }, 2000);
  });
  return button;
}

function detailsOf(plugin) {
  const items = [
    ...plugin.skills.map((skill) => ['스킬', skill.name, skill.description]),
    ...plugin.servers.map((server) => ['MCP', server.name, server.url ?? [server.command, ...server.args].join(' ')]),
  ];
  const box = el('details');
  box.append(el('summary', '', '들어 있는 것'));
  const list = el('dl');
  items.forEach(([kind, name, text]) => list.append(el('dt', '', `${kind} ${name}`), el('dd', kind === 'MCP' ? 'code' : '', text)));
  box.append(list);
  return box;
}

function cardOf(plugin) {
  const card = el('article');
  card.id = plugin.name;
  const head = el('h2', '', plugin.title);
  if (plugin.recommended) head.append(el('span', 'badge', '추천'));
  const commands = installCommands(store, plugin, byId('agent').value).join('\n');
  const install = el('div', 'install');
  install.append(el('pre', '', commands), copyButton(commands));
  const meta = el('p', 'meta', `${plugin.name} · ${plugin.version} · ${store.categories[plugin.category]}`);
  const stars = formatStars(plugin.stars);
  if (stars) meta.append(` · ★ ${stars}`);
  if (plugin.sourceRepo) {
    const link = el('a', 'upstream', plugin.sourceRepo);
    link.href = `https://github.com/${plugin.sourceRepo}`;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    meta.append(' · ', link);
  }
  card.append(head, meta, el('p', '', plugin.summary));
  if (plugin.requires.length > 0) card.append(el('p', 'need', `미리 있어야 하는 것: ${plugin.requires.join(', ')}`));
  const envVars = plugin.servers.flatMap((server) => server.envVars);
  if (envVars.length > 0) card.append(el('p', 'need', `읽는 환경 변수: ${envVars.join(', ')}`));
  card.append(install, detailsOf(plugin));
  return card;
}

function draw() {
  const found = filterPlugins(store.plugins, { query: byId('search').value, category });
  byId('count').textContent = found.length > 0 ? `플러그인 ${found.length}개` : '맞는 플러그인이 없습니다. 다른 말로 찾아보세요.';
  byId('list').replaceChildren(...found.map(cardOf));
  byId('categories').querySelectorAll('button').forEach((button) => button.setAttribute('aria-pressed', String(button.value === category)));
}

byId('repo').href = `https://github.com/${store.repo}`;
Object.entries(AGENTS).forEach(([value, label]) => byId('agent').append(new Option(label, value)));
Object.entries({ '': '전체', ...store.categories }).forEach(([value, label]) => {
  const button = el('button', '', label);
  button.type = 'button';
  button.value = value;
  button.addEventListener('click', () => { category = value; draw(); });
  byId('categories').append(button);
});
byId('search').addEventListener('input', draw);
byId('agent').addEventListener('change', draw);
draw();
