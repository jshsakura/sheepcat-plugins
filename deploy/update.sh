#!/usr/bin/env bash
# 최신 main 을 받아 조회 페이지를 만들고 띄웁니다. 처음에도, 갱신할 때도 이것만 부릅니다.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" -w /repo node:22-alpine sh -c 'node scripts/check.mjs && node scripts/build-site.mjs'
# dist 를 새로 만들면 예전 폴더를 물고 있던 컨테이너에 보이지 않으므로 다시 만듭니다.
docker compose -f deploy/docker-compose.yml up -d --force-recreate
for _ in $(seq 1 20); do
  curl -fsS "http://127.0.0.1:${PORT:-38610}/store.json" >/dev/null 2>&1 && { echo "http://127.0.0.1:${PORT:-38610} 에서 답합니다."; exit 0; }
  sleep 0.5
done
echo "페이지가 10초 안에 답하지 않았습니다." >&2
exit 1
