// marketplace.json, catalog.json, plugins/ 세 곳이 서로 맞는지 봅니다. 어긋난 것을 모두 적고 실패로 끝냅니다.
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = process.argv[2] ?? join(dirname(fileURLToPath(import.meta.url)), '..');
const readJson = (path) => JSON.parse(readFileSync(join(root, path), 'utf8'));
const problems = [];
const expect = (isOk, message) => { if (!isOk) problems.push(message); };

const market = readJson('.claude-plugin/marketplace.json');
const catalog = readJson('catalog.json');
const folders = readdirSync(join(root, 'plugins')).sort();
const sameNames = (names) => [...names].sort().join() === folders.join();

expect(catalog.marketplace === market.name, 'catalog.json 의 marketplace 가 마켓 이름과 다릅니다');
expect(sameNames(market.plugins.map((plugin) => plugin.name)), 'marketplace.json 과 plugins/ 의 이름이 다릅니다');
expect(sameNames(Object.keys(catalog.plugins)), 'catalog.json 과 plugins/ 의 이름이 다릅니다');

for (const name of folders) {
  const manifest = readJson(`plugins/${name}/.claude-plugin/plugin.json`);
  const entry = market.plugins.find((plugin) => plugin.name === name);
  const meta = catalog.plugins[name] ?? {};
  expect(manifest.name === name, `${name}: plugin.json 의 이름이 폴더와 다릅니다`);
  expect(/^\d+\.\d+\.\d+$/.test(manifest.version ?? ''), `${name}: version 이 1.2.3 꼴이 아닙니다`);
  expect(entry?.source === `./plugins/${name}`, `${name}: marketplace.json 의 source 가 폴더와 다릅니다`);
  expect(entry?.description === manifest.description && meta.summary === manifest.description, `${name}: 세 파일의 설명이 다릅니다`);
  expect(meta.category in catalog.categories && entry?.category === meta.category, `${name}: category 가 없거나 다릅니다`);
  expect(Boolean(meta.title) && typeof meta.recommended === 'boolean' && meta.agents?.length > 0, `${name}: catalog.json 에 title, recommended, agents 가 있어야 합니다`);

  const hasMcp = existsSync(join(root, `plugins/${name}/.mcp.json`));
  expect((meta.kind === 'mcp') === hasMcp, `${name}: kind 와 .mcp.json 이 맞지 않습니다`);
  if (!hasMcp) continue;
  const servers = readJson(`plugins/${name}/.mcp.json`).mcpServers;
  expect(meta.mcpServer in servers, `${name}: catalog.json 의 mcpServer 가 .mcp.json 에 없습니다`);
  for (const [server, { command, url, args = [], env = {}, env_vars: envVars = [] }] of Object.entries(servers)) {
    expect(!Object.values(env).some((value) => /\$\{?\w/.test(value)), `${name}/${server}: env 에 변수를 적지 말고 env_vars 에 이름을 적습니다`);
    // 없으면 못 쓰는 비밀값만 봅니다. 기본 지역 같은 고르는 값은 적지 않아도 됩니다.
    const unlisted = envVars.filter((key) => /(KEY|TOKEN|SECRET|PASSWORD)$/.test(key) && !meta.requires?.includes(key));
    expect(unlisted.length === 0, `${name}/${server}: catalog.json 의 requires 에 ${unlisted.join(', ')} 을(를) 적어야 합니다`);
    if (url) { expect(url.startsWith('https://'), `${name}/${server}: url 은 https 여야 합니다`); continue; }
    expect(['uvx', 'npx'].includes(command) || command?.startsWith('${CLAUDE_PLUGIN_ROOT}/'), `${name}/${server}: 이 컴퓨터에만 있는 명령입니다`);
    expect(!['uvx', 'npx'].includes(command) || args.some((arg) => /(==|@)\d+\.\d+/.test(arg)), `${name}/${server}: 판을 고정해야 합니다`);
  }
}

problems.forEach((problem) => console.error(`✗ ${problem}`));
if (problems.length > 0) process.exit(1);
console.log(`플러그인 ${folders.length}개가 모두 맞습니다.`);
