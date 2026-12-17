import { AGENTS, filterPlugins, formatStars, installCommands } from './model.js';

const store = JSON.parse(document.getElementById('store').textContent);
const byId = (id) => document.getElementById(id);
const el = (tag, className, text) => Object.assign(document.createElement(tag), { className: className ?? '', textContent: text ?? '' });
let category = '';
let agent = 'claude';

const SVG_NS = 'http://www.w3.org/2000/svg';
const ICONS = {
  all: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  harness: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
  sns: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
  info: '<circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="8.01"/><line x1="12" y1="12" x2="12" y2="16"/>',
  docs: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/>',
  media: '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/>',
  browser: '<circle cx="12" cy="12" r="9"/><line x1="3" y1="12" x2="21" y2="12"/><path d="M12 3a13 13 0 0 1 0 18 13 13 0 0 1 0-18"/>',
  life: '<rect x="3" y="4" width="18" height="18" rx="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>',
  claude: '<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/>',
  codex: '<polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>',
  opencode: '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
  plug: '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a6 6 0 0 1-12 0V8z"/>',
  star: '<polygon points="12 2 15.1 8.3 22 9.3 17 14.1 18.2 21 12 17.7 5.8 21 7 14.1 2 9.3 8.9 8.3 12 2"/>',
  link: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/>',
  copy: '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  check: '<polyline points="20 6 9 17 4 12"/>',
  chevron: '<polyline points="6 9 12 15 18 9"/>',
  layers: '<polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
  skill: '<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>',
  mcp: '<rect x="4" y="4" width="16" height="6" rx="2"/><rect x="4" y="14" width="16" height="6" rx="2"/><line x1="8" y1="7" x2="8.01" y2="7"/><line x1="8" y1="17" x2="8.01" y2="17"/>',
  warn: '<circle cx="12" cy="12" r="9"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/>',
};

function icon(name, className = 'ic') {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('class', className);
  svg.innerHTML = ICONS[name] ?? ICONS.plug;
  return svg;
}

function copyButton(text) {
  const button = el('button', 'copy');
  button.type = 'button';
  const label = el('span', '', '복사');
  let iconEl = icon('copy');
  button.append(iconEl, label);
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(text);
      label.textContent = '복사됨';
      button.classList.add('is-copied');
      const next = icon('check');
      iconEl.replaceWith(next);
      iconEl = next;
    } catch {
      label.textContent = '직접 복사';
    }
    setTimeout(() => {
      label.textContent = '복사';
      button.classList.remove('is-copied');
      const next = icon('copy');
      iconEl.replaceWith(next);
      iconEl = next;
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

  const label = el('span', 'acc-label');
  label.append(icon('layers'), el('span', '', parts.join(' · ')));
  trigger.append(label, icon('chevron', 'ic acc-chevron'));

  const panel = el('div', 'acc-panel');
  panel.id = panelId;
  panel.hidden = true;
  items.forEach(([kind, name, text, isCode]) => {
    const row = el('div', 'acc-item');
    const badge = el('span', kind === 'MCP' ? 'acc-kind is-mcp' : 'acc-kind');
    badge.append(icon(kind === 'MCP' ? 'mcp' : 'skill'), el('span', '', kind));
    row.append(
      badge,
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

  const title = el('h2', 'card-title');
  title.append(icon(plugin.category || 'plug'), el('span', '', plugin.title));
  if (plugin.recommended) title.append(el('span', 'badge', '추천'));

  const meta = el('div', 'meta');
  meta.append(el('span', 'meta-item', `${plugin.name} · v${plugin.version}`));
  const stars = formatStars(plugin.stars);
  if (stars) {
    const starEl = el('span', 'meta-item meta-star');
    starEl.append(icon('star'), el('span', '', stars));
    meta.append(starEl);
  }
  if (plugin.sourceRepo) {
    const link = el('a', '');
    link.href = `https://github.com/${plugin.sourceRepo}`;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.append(el('span', '', plugin.sourceRepo), icon('link'));
    meta.append(link);
  }

  const head = el('div', 'card-head');
  head.append(title, meta);

  const commands = installCommands(store, plugin, agent).join('\n');
  const install = el('div', 'install');
  install.append(el('pre', '', commands), copyButton(commands));

  card.append(head, el('p', 'summary', plugin.summary));
  if (plugin.requires.length > 0) {
    const p = el('p', 'need');
    p.append(icon('warn'), el('span', '', `필요: ${plugin.requires.join(', ')}`));
    card.append(p);
  }
  const envVars = plugin.servers.flatMap((server) => server.envVars);
  if (envVars.length > 0) {
    const p = el('p', 'need');
    p.append(icon('warn'), el('span', '', `환경 변수: ${envVars.join(', ')}`));
    card.append(p);
  }
  card.append(install, accordionOf(plugin));
  return card;
}

function draw() {
  const search = byId('search');
  const found = filterPlugins(store.plugins, { query: search ? search.value : '', category });
  const count = byId('count');
  if (count) count.textContent = `${found.length}개`;
  const list = byId('list');
  if (list) list.replaceChildren(...found.map(cardOf));
  byId('categories')?.querySelectorAll('button').forEach((button) => {
    button.setAttribute('aria-selected', String(button.value === category));
  });
  byId('agents')?.querySelectorAll('button').forEach((button) => {
    button.setAttribute('aria-pressed', String(button.value === agent));
  });
}

const repo = byId('repo');
if (repo) repo.href = `https://github.com/${store.repo}`;

const agentsBox = byId('agents');
if (agentsBox) {
  Object.entries(AGENTS).forEach(([value, label]) => {
    const button = el('button', '');
    button.type = 'button';
    button.value = value;
    button.append(icon(value), el('span', '', label));
    button.addEventListener('click', () => { agent = value; draw(); });
    agentsBox.append(button);
  });
}

const catsBox = byId('categories');
if (catsBox) {
  Object.entries({ '': '전체', ...store.categories }).forEach(([value, label]) => {
    const button = el('button', 'tc-tab');
    button.type = 'button';
    button.role = 'tab';
    button.value = value;
    button.append(icon(value || 'all'), el('span', '', label), el('span', 'tab-dot'));
    button.addEventListener('click', () => { category = value; draw(); });
    catsBox.append(button);
  });
}

byId('search')?.addEventListener('input', draw);
draw();
