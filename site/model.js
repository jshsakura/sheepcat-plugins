// 화면을 모르는 계산입니다. 설치 명령과 거르기를 맡습니다.
export const AGENTS = Object.freeze({ claude: 'Claude Code', codex: 'Codex', opencode: 'OpenCode' });

export function formatStars(stars) {
  if (!Number.isFinite(stars) || stars <= 0) return '';
  if (stars >= 1000) return `${(stars / 1000).toFixed(1).replace(/\.0$/, '')}k`;
  return String(stars);
}

export function filterPlugins(plugins, { query = '', category = '' } = {}) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return plugins
    .filter((plugin) => !category || plugin.category === category)
    .filter((plugin) => {
      const text = [plugin.name, plugin.title, plugin.summary, plugin.sourceRepo ?? '', ...plugin.skills.map((skill) => skill.name), ...plugin.servers.map((server) => server.name)].join(' ').toLowerCase();
      return words.every((word) => text.includes(word));
    })
    .sort((a, b) => Number(b.recommended) - Number(a.recommended) || (b.stars ?? 0) - (a.stars ?? 0));
}

const shellWord = (word) => (/^[\w@%+=:,./-]+$/.test(word) ? word : `'${word.replaceAll("'", "'\\''")}'`);

// 설치 명령입니다. 마켓을 읽는 CLI 는 그것을 쓰고, OpenCode 는 MCP 서버를 하나씩 더합니다.
export function installCommands(store, plugin, agent) {
  const id = `${plugin.name}@${store.marketplace}`;
  if (agent === 'claude') return [`claude plugin marketplace add ${store.repo}`, `claude plugin install ${id}`];
  if (agent === 'codex') return [`codex plugin marketplace add ${store.repo}`, `codex plugin add ${id}`];
  const servers = plugin.servers.map((server) => (server.url
    ? `opencode mcp add --global --url ${shellWord(server.url)} ${server.name}`
    : `opencode mcp add --global ${server.name} -- ${[server.command, ...server.args].map(shellWord).join(' ')}`));
  if (plugin.skills.length === 0) return servers;
  const folder = `/tmp/${store.marketplace}`;
  return [
    ...servers,
    `git clone --depth 1 https://github.com/${store.repo} ${folder}`,
    'mkdir -p ~/.agents/skills',
    `cp -r ${folder}/plugins/${plugin.name}/skills/* ~/.agents/skills/`,
  ];
}
