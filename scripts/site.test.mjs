import test from 'node:test';
import assert from 'node:assert/strict';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readStore } from './bundle.mjs';
import { filterPlugins, formatStars, installCommands } from '../site/model.js';

const store = { repo: 'o/r', ...readStore(join(dirname(fileURLToPath(import.meta.url)), '..')) };
const weather = store.plugins.find((plugin) => plugin.name === 'korea-weather-time');
const browser = store.plugins.find((plugin) => plugin.name === 'browser-check');

test('번들에서 스킬과 MCP 서버, 환경 변수 이름을 읽는다', () => {
  assert.equal(weather.servers[0].command, 'uvx');
  assert.deepEqual(weather.servers[0].envVars, ['KMA_SERVICE_KEY', 'KMA_DEFAULT_LOCATION']);
  assert.ok(weather.skills[0].description.length > 0);
});

test('제목, 설명, 서버 이름으로 찾고 추천을 앞에 둔다', () => {
  assert.deepEqual(filterPlugins(store.plugins, { query: '기상청' }).map((p) => p.name), ['korea-weather-time']);
  assert.deepEqual(filterPlugins(store.plugins, { query: 'PLAYWRIGHT' }).map((p) => p.name), ['browser-check']);
  assert.equal(filterPlugins(store.plugins, { query: '없는말' }).length, 0);
  const order = filterPlugins(store.plugins).map((p) => p.recommended);
  assert.deepEqual(order, [...order].sort((a, b) => Number(b) - Number(a)));
});

test('에이전트마다 맞는 설치 명령을 준다', () => {
  assert.equal(installCommands(store, weather, 'claude')[1], 'claude plugin install korea-weather-time@sheepcat-plugins');
  assert.equal(installCommands(store, weather, 'codex')[1], 'codex plugin add korea-weather-time@sheepcat-plugins');
  assert.equal(installCommands(store, weather, 'opencode')[0], 'opencode mcp add --global korea-weather-time -- uvx oc-korea-weather-time-mcp==0.1.0');
});

test('세미콜론이 든 인자는 따옴표로 감싸 셸이 끊지 않게 한다', () => {
  assert.match(installCommands(store, browser, 'opencode')[0], /--blocked-origins 'http:\/\/169\.254\.169\.254;/);
});

test('GitHub 스타 수를 보기 좋게 줄이고 같은 추천 안에서는 스타 순으로 정렬한다', () => {
  assert.equal(formatStars(0), '');
  assert.equal(formatStars(449), '449');
  assert.equal(formatStars(3344), '3.3k');
  assert.equal(formatStars(202155), '202.2k');
  const sorted = filterPlugins([
    { name: 'a', title: 'A', summary: '', category: 'info', recommended: true, stars: 100, skills: [], servers: [] },
    { name: 'b', title: 'B', summary: '', category: 'info', recommended: true, stars: 5000, skills: [], servers: [] },
    { name: 'c', title: 'C', summary: '', category: 'info', recommended: false, stars: 9999, skills: [], servers: [] },
  ]);
  assert.deepEqual(sorted.map((p) => p.name), ['b', 'a', 'c']);
});
