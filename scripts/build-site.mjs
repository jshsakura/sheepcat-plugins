// 조회 페이지를 dist/ 에 만듭니다. 바깥 파일을 부르지 않는 정적 페이지입니다.
import { cpSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { readStore } from './bundle.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const dist = join(root, 'dist');
// </script> 나 주석으로 데이터가 태그를 벗어나지 못하게 합니다.
const inlineJson = (value) => JSON.stringify(value).replace(/</g, '\\u003c');

const store = { repo: 'jshsakura/sheepcat-plugins', ...readStore(root) };
rmSync(dist, { recursive: true, force: true });
mkdirSync(dist, { recursive: true });
cpSync(join(root, 'site'), dist, { recursive: true });
const page = readFileSync(join(root, 'site/index.html'), 'utf8').replace('__STORE__', () => inlineJson(store));
writeFileSync(join(dist, 'index.html'), page);
writeFileSync(join(dist, 'store.json'), `${JSON.stringify(store, null, 2)}\n`);
console.log(`dist/ 에 플러그인 ${store.plugins.length}개를 담았습니다.`);
