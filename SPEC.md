# 플러그인 규격 v1

스킬과 MCP 서버는 어느 에이전트에서나 같은 물건입니다. 다른 것은 설정 파일의 자리와 꼴뿐입니다. 그래서 정의는 한 벌만 두고, 에이전트마다 다른 부분은 설치하는 쪽이 맡습니다.

## 번들

```
plugins/<이름>/
  .claude-plugin/plugin.json   이름, 판, 설명 (필수)
  skills/<스킬>/SKILL.md       공통 스킬
  .mcp.json                    공통 MCP 서버
  hooks/ commands/ agents/     Claude 에서만 되는 것 (선택)
```

- 공통 부분은 `skills/` 와 `.mcp.json` 입니다. 하나 이상 있어야 합니다.
- Claude 전용 부분이 있으면 `catalog.json` 의 `agents` 를 `["claude"]` 로 적습니다.

## MCP 정의

| 칸 | 뜻 |
|---|---|
| `command`, `args` | 실행 명령입니다. `uvx` 나 `npx` 로 부르고 판을 고정합니다 |
| `env_vars` | 환경에서 넘겨받을 변수의 **이름** 목록입니다. 키는 여기에만 적습니다 |
| `env` | 비밀이 아닌 고정값입니다. `${이름}` 은 쓰지 않습니다 |
| `type: "http"`, `url` | 원격 서버입니다. https 만 받습니다 |

`env` 에 `${이름}` 을 쓰지 않는 까닭은 2026-12-16 에 잰 결과 때문입니다. 환경 변수를 찍는 가짜 서버를 붙여 확인했습니다.

| 적는 법 | Claude Code 2.1.348 | Codex 0.178.0 | OpenCode 2.2.7 |
|---|---|---|---|
| `"env": {"KEY": "${KEY:-}"}` | 값이 들어감 | `${KEY:-}` 글자가 그대로 들어감 | 재지 않음 |
| `"env_vars": ["KEY"]` | 값이 들어감 | 값이 들어감 | 이 칸 없이도 환경을 물려받음 |

## 에이전트마다 설치하는 길

| 에이전트 | 길 | 변환 |
|---|---|---|
| Claude | `claude plugin marketplace add`, `claude plugin install` | 없음 |
| Codex | `codex plugin marketplace add`, `codex plugin add` | 없음. `.claude-plugin/marketplace.json` 과 `.mcp.json` 을 그대로 읽습니다 |
| OpenCode | `opencode.json` 의 `mcp.servers.<이름>` 에 `type: "local"` 과 배열 `command` 로 씀. 스킬은 `~/.agents/skills` | 필요 |
| Gemini | 정하지 않음 | 필요 |

마켓을 읽는 CLI 가 있으면 그것을 씁니다. 변환기는 그런 길이 없는 에이전트에만 만듭니다.

변환기는 두 조각으로 나눕니다.

1. **읽기:** 번들 폴더를 받아 `{name, version, skills[], servers[]}` 로 만듭니다. 에이전트를 모릅니다.
2. **쓰기:** 그 값을 받아 에이전트 하나의 설정으로 바꿉니다. 자기가 쓴 것만 고치고 지우며, 같은 이름으로 사람이 둔 설정은 건드리지 않습니다.

## catalog.json

`marketplace.json` 은 에이전트가 읽고, `catalog.json` 은 사람에게 보여 주는 화면이 읽습니다. 설치에는 쓰지 않습니다.

| 칸 | 뜻 |
|---|---|
| `title`, `summary`, `category`, `recommended` | 화면에 보일 제목, 설명, 갈래, 추천 여부 |
| `agents` | 쓸 수 있는 에이전트 |
| `kind` | `skill` 또는 `mcp` |
| `requires` | 미리 있어야 하는 명령과 API 키의 환경 변수 이름. `env_vars` 의 키를 빠뜨리면 검사가 실패합니다 |
| `sourceRepo`, `stars` | `.mcp.json` 이 실제로 내려받는 패키지의 GitHub 저장소와 별 개수. 이름이 비슷한 다른 저장소가 아닌지 패키지 쪽에서 확인합니다 |
| `sheepcatTool`, `mcpServer` | 같은 MCP 서버를 까는 SheepCat 도구 탭의 이름과 등록 이름. 두 벌 설치를 막는 데 씁니다 |

## 다른 저장소의 마켓

같은 꼴의 `.claude-plugin/marketplace.json` 이 있는 공개 저장소면 무엇이든 더할 수 있습니다. 플러그인은 사용자의 권한으로 프로그램을 실행합니다. 그래서 다른 저장소는 사람이 주소를 보고 직접 더할 때만 등록하고, 저절로 더하지 않습니다. `catalog.json` 이 없으면 `marketplace.json` 의 이름과 설명만 보여 줍니다.
