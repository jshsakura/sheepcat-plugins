import { AGENTS, filterPlugins, formatStars, installCommands } from './model.js';

const store = JSON.parse(document.getElementById('store').textContent);
const byId = (id) => document.getElementById(id);
const el = (tag, className, text) => Object.assign(document.createElement(tag), { className: className ?? '', textContent: text ?? '' });
let category = '';
let agent = 'claude';

function copyButton(text) {
  const button = el('button', 'copy', '복사');
  button.type = 'button';
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = '복사됨';
      button.classList.add('is-copied');
    } catch {
      button.textContent = '직접 복사';
    }
    setTimeout(() => {
      button.textContent = '복사';
      button.classList.remove('is-copied');
    }, 2000);
  });
  return button;
}

function accordionOf(plugin) {
  const items = [
    ...plugin.skills.map((skill) => ['SKILL', skill.name, skill.description, false]),
    ...plugin.servers.map((server) => ['MCP', server.name, server.url ?? [server.command, ...server.args].join(' '), true]),
  ];
  const parts = [];
  if (plugin.skills.length > 0) parts.push(`스킬 ${plugin.skills.length}`);
  if (plugin.servers.length > 0) parts.push(`MCP ${plugin.servers.length}`);

  const wrap = el('div', 'acc');
  const trigger = el('button', 'acc-trigger');
  trigger.type = 'button';
  trigger.setAttribute('aria-expanded', 'false');
  const panelId = `acc-${plugin.name}`;
  trigger.setAttribute('aria-controls', panelId);
  trigger.append(el('span', '', parts.join(' · ')), el('span', 'acc-chevron', '▾'));

  const panel = el('div', 'acc-panel');
  panel.id = panelId;
  panel.hidden = true;
  items.forEach(([kind, name, text, isCode]) => {
    const row = el('div', 'acc-item');
    row.append(
      el('span', kind === 'MCP' ? 'acc-kind is-mcp' : 'acc-kind', kind),
      el('span', 'acc-name', name),
      el('span', isCode ? 'acc-desc is-code' : 'acc-desc', text),
    );
    panel.append(row);
  });

  trigger.addEventListener('click', () => {
    const open = trigger.getAttribute('aria-expanded') === 'true';
    trigger.setAttribute('aria-expanded', String(!open));
    panel.hidden = open;
  });

  wrap.append(trigger, panel);
  return wrap;
}

function cardOf(plugin) {
  const card = el('article', 'card');
  card.id = plugin.name;

  const title = el('h2', 'card-title', plugin.title);
  if (plugin.recommended) title.append(el('span', 'badge', '추천'));

  const meta = el('div', 'meta');
  meta.append(el('span', '', `${plugin.name} · v${plugin.version}`));
  const stars = formatStars(plugin.stars);
  if (stars) meta.append(el('span', '', `★ ${stars}`));
  if (plugin.sourceRepo) {
    const link = el('a', '', plugin.sourceRepo);
    link.href = `https://github.com/${plugin.sourceRepo}`;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    meta.append(link);
  }

  const head = el('div', 'card-head');
  head.append(title, meta);

  const commands = installCommands(store, plugin, agent).join('\n');
  const install = el('div', 'install');
  install.append(el('pre', '', commands), copyButton(commands));

  card.append(head, el('p', 'summary', plugin.summary));
  if (plugin.requires.length > 0) card.append(el('p', 'need', `필요: ${plugin.requires.join(', ')}`));
  const envVars = plugin.servers.flatMap((server) => server.envVars);
  if (envVars.length > 0) card.append(el('p', 'need', `환경 변수: ${envVars.join(', ')}`));
  card.append(install, accordionOf(plugin));
  return card;
}

function draw() {
  const found = filterPlugins(store.plugins, { query: byId('search').value, category });
  byId('count').textContent = `${found.length}개`;
  byId('list').replaceChildren(...found.map(cardOf));
  byId('categories').querySelectorAll('button').forEach((button) => {
    button.setAttribute('aria-selected', String(button.value === category));
  });
  byId('agents').querySelectorAll('button').forEach((button) => {
    button.setAttribute('aria-pressed', String(button.value === agent));
  });
}

byId('repo').href = `https://github.com/${store.repo}`;

Object.entries(AGENTS).forEach(([value, label]) => {
  const button = el('button', '', label);
  button.type = 'button';
  button.value = value;
  button.addEventListener('click', () => { agent = value; draw(); });
  byId('agents').append(button);
});

Object.entries({ '': '전체', ...store.categories }).forEach(([value, label]) => {
  const button = el('button', 'tc-tab', label);
  button.type = 'button';
  button.role = 'tab';
  button.value = value;
  button.append(el('span', 'tab-dot'));
  button.addEventListener('click', () => { category = value; draw(); });
  byId('categories').append(button);
});

byId('search').addEventListener('input', draw);
draw();
