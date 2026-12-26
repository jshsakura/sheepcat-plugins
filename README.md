# sheepcat-plugins

조회 페이지: https://jshsakura.github.io/sheepcat-plugins/

SheepCat 고양이와 Claude Code 에서 쓰는 플러그인과 MCP 서버 모음입니다. SheepCat 이 없어도 Claude Code 만 있으면 설치할 수 있습니다.

## 설치

```bash
claude plugin marketplace add jshsakura/sheepcat-plugins
claude plugin install sheepcat-starter@sheepcat-plugins
```

Codex 에서는 `codex plugin marketplace add jshsakura/sheepcat-plugins` 로 더하고 `codex plugin add <이름>@sheepcat-plugins` 로 설치합니다. 설치한 것은 새로 여는 세션부터 적용됩니다.

## 플러그인

| 이름 | 하는 일 | 필요한 것 |
|---|---|---|
| `sheepcat-starter` | 일을 넘기는 글 쓰기, 스토어에 플러그인 더하기 (스킬) | 없음 |
| `korea-weather-time` | 기상청 날씨와 시간대 변환 (MCP) | `uvx`, 날씨는 `KMA_SERVICE_KEY` |
| `kinocut-video` | 영상 자르기, 잇기, 자막 (MCP) | `uvx`, `ffmpeg` |
| `ghost-blog` | 고스트 블로그에 글 초안 만들기, 고치기, 발행, 예약 (MCP) | `python3`, `GHOST_URL`, `GHOST_ADMIN_API_KEY` |
| `news-desk` | 콘텐츠 엔진의 뉴스 수집, 번역, 발행, 수집기 설정 (MCP) | `python3`, `CONTENT_ENGINE_URL`, `CONTENT_ENGINE_TOKEN` |
| `browser-check` | 화면을 열어 확인하기 (MCP) | `npx`, Playwright 용 Chromium |

키는 Claude 를 띄우는 환경에서 읽습니다. 저장소나 설정 파일에 적지 않습니다.

```bash
export KMA_SERVICE_KEY="공공데이터포털에서 받은 일반 인증키(Decoding)"
export KMA_DEFAULT_LOCATION="서울"
```

## SheepCat 도구 탭과 함께 쓸 때

SheepCat 컨테이너에는 도구 탭에서 설치하는 날씨, 그림·영상, 브라우저 도구가 따로 있습니다. 같은 MCP 서버이므로 한쪽만 설치합니다. 둘 다 설치하면 같은 도구가 두 벌 보입니다.

컨테이너 안에서는 도구 탭을 권합니다. Chromium 이 쓰는 시스템 라이브러리와 ffmpeg 까지 함께 설치합니다. 이 스토어의 MCP 플러그인은 그 밖의 컴퓨터에서 쓰기 좋습니다.

## 구조

```
.claude-plugin/marketplace.json   Claude Code 가 읽는 목록
catalog.json                      SheepCat 화면이 읽는 제목, 갈래, 추천 여부
plugins/<이름>/
  .claude-plugin/plugin.json
  .mcp.json                       MCP 서버가 있을 때
  skills/<스킬>/SKILL.md
SPEC.md                           번들 규격과 에이전트마다 다른 점
site/, scripts/build-site.mjs     조회 페이지
.github/workflows/check.yml       검사하고, main 이면 조회 페이지를 GitHub Pages 에 올리는 일
scripts/check.mjs                 세 곳이 서로 맞는지 보는 검사
```

`catalog.json` 의 `mcpServer` 는 도구 탭이 등록하는 MCP 이름입니다. 두 벌 설치를 막는 데 씁니다.

플러그인을 더하는 차례는 `plugins/sheepcat-starter/skills/add-plugin/SKILL.md` 에 있습니다.

## 라이선스

MIT. MCP 서버는 각자의 라이선스를 따릅니다.
