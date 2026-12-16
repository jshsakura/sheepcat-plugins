// 번들 폴더를 읽어 에이전트를 모르는 한 가지 꼴로 만듭니다(SPEC.md 의 "읽기").
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));

const frontmatterOf = (text) => Object.fromEntries(
  (text.match(/^---\n([\s\S]*?)\n---/)?.[1] ?? '').split('\n')
    .map((line) => line.match(/^([\w-]+):\s*(.*)$/)).filter(Boolean).map(([, key, value]) => [key, value]),
);

export function readBundle(root, name) {
  const folder = join(root, 'plugins', name);
  const { version } = readJson(join(folder, '.claude-plugin/plugin.json'));
  const skillsFolder = join(folder, 'skills');
  const skills = !existsSync(skillsFolder) ? [] : readdirSync(skillsFolder).sort().map((skill) => {
    const { description = '' } = frontmatterOf(readFileSync(join(skillsFolder, skill, 'SKILL.md'), 'utf8'));
    return { name: skill, description };
  });
  const mcpFile = join(folder, '.mcp.json');
  const servers = !existsSync(mcpFile) ? [] : Object.entries(readJson(mcpFile).mcpServers).map(([server, value]) => ({
    name: server, command: value.command ?? null, args: value.args ?? [], url: value.url ?? null, envVars: value.env_vars ?? [],
  }));
  return { name, version, skills, servers };
}

export function readStore(root) {
  const catalog = readJson(join(root, 'catalog.json'));
  const plugins = Object.entries(catalog.plugins).map(([name, meta]) => ({ ...meta, ...readBundle(root, name) }));
  return { marketplace: catalog.marketplace, categories: catalog.categories, plugins };
}
