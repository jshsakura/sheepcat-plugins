---
name: add-plugin
description: sheepcat-plugins 스토어에 새 플러그인이나 MCP 서버를 더합니다. 스토어 저장소 안에서 플러그인을 만들거나 판을 올릴 때 씁니다.
---

# 스토어에 플러그인 더하기

1. `plugins/<이름>/.claude-plugin/plugin.json` 을 만듭니다. 이름은 소문자와 붙임표만 씁니다.
2. 담을 것을 넣습니다.
   - 스킬은 `skills/<스킬>/SKILL.md` 에 둡니다.
   - MCP 서버는 `.mcp.json` 의 `mcpServers` 에 적습니다. `uvx` 나 `npx` 로 부르고 판을 고정합니다.
   - 함께 담은 파일은 `${CLAUDE_PLUGIN_ROOT}/...` 로 가리킵니다. 이 컴퓨터에만 있는 경로는 적지 않습니다.
   - 키는 `env_vars` 에 이름만 적습니다. `env` 에 `${이름}` 을 적으면 Codex 가 풀지 않고 글자 그대로 넘깁니다.
3. `.claude-plugin/marketplace.json` 과 `catalog.json` 에 같은 이름으로 더합니다.
4. 내용을 바꿨으면 `plugin.json` 의 `version` 을 올립니다. 올리지 않으면 이미 설치한 사람에게 갱신이 가지 않습니다.
5. `node scripts/check.mjs` 와 `claude plugin validate --strict .` 가 통과하는지 봅니다.
6. 임시 폴더를 `CLAUDE_CONFIG_DIR` 로 두고 `claude plugin marketplace add ./` 와 `claude plugin install <이름>@sheepcat-plugins` 를 실제로 해 봅니다.
