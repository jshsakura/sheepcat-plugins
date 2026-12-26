---
name: news-desk
description: 콘텐츠 엔진의 게임 뉴스를 모으고 번역하고 발행합니다. 사용자가 "뉴스 모아 와", "수집 돌려", "뭐 모였어", "이거 번역해", "막힌 글 왜 막혔어", "수집기 꺼", "주기 바꿔", "발행해" 라고 할 때 씁니다.
---

# 뉴스 데스크

`news-desk` MCP 서버의 도구를 씁니다. 엔진이 하던 수집, 번역, 발행을 그대로 시킵니다.

| 할 일 | 도구 |
|---|---|
| 지금 상태 보기 | `news_status` |
| 수집기와 설정 보기 | `news_sources` (category) |
| 수집기 설정 바꾸기 | `news_source_set` (name, enabled, cron, auto_pipeline) |
| 수집 지금 돌리기 | `news_collect` (name, limit) |
| 모은 글 보기 | `news_items` (search, source, category, page) |
| 모은 글 빼기, 되살리기 | `news_exclude` (id, reason, restore) |
| 글마다 진행 보기 | `news_flow` (page) |
| 골라서 초안 만들기 | `news_make_drafts` (ids, translate) |
| 번역 걸기 | `news_translate` (draft_ids), `news_retry_failed` |
| 초안 보기 | `news_drafts` (status), `news_draft` (id) |
| 초안 고치기 | `news_draft_edit` (id, title, body, excerpt, tags, publish_at) |
| 고스트로 보내기 | `news_publish` (id, public) |
| 한 번에 돌리기 | `news_pipeline` (sources, limit, end) |
| 배치 보기와 돌리기 | `news_jobs`, `news_job_run` (key), `news_runs` |

## 순서

1. "뉴스 모아 와" 는 `news_collect` 로 수집을 걸고, 조금 뒤 `news_items` 로 새로 모인 글을 보여 줍니다. 수집은 뒤에서 돌아서 바로 끝나지 않습니다.
2. 번역할 글을 고르면 `news_make_drafts` 에 `translate: true` 로 초안을 만들고 번역을 겁니다. 번역은 글 하나에 몇 분 걸립니다. `news_drafts` 의 `status` 와 `progress` 로 봅니다.
3. 번역이 끝나면 `news_draft` 로 본문을 읽고 사용자에게 제목과 요점을 보여 줍니다.
4. 사용자가 발행하라고 하면 `news_publish` 에 `public: true` 로 보냅니다. 말이 없으면 `public` 없이 보내 고스트 초안으로 둡니다.

## 지킬 것

- **공개와 예약은 사용자 승인 뒤에만 합니다.** `news_publish` 의 `public: true`, `news_pipeline` 의 `end: queue` 와 `end: published`, `news_source_set` 의 `auto_pipeline: true` 는 독자에게 글이 나가는 길입니다. 사용자가 이 대화에서 분명히 말한 뒤에만 씁니다.
- 엔진이 발행을 막으면 답의 `error` 에 까닭이 옵니다. 막은 것은 엔진의 발행 명세입니다. 다른 길로 내보내려 하지 않고, 까닭을 사용자에게 알리고 `news_draft_edit` 로 고칠 수 있는 것만 고칩니다.
- 설정은 사용자가 바꾸라고 한 수집기만 바꿉니다. 바꾼 뒤 `applied` 가 false 면 스케줄러가 아직 읽지 않았다는 뜻이니 그대로 알립니다.
- `news_draft_edit` 의 `body` 는 본문 전체를 바꿉니다. `news_draft` 가 준 본문이 잘렸으면(`body_chars` 가 8,000 을 넘으면) 본문을 고치지 않습니다.
- 지우기와 발행 되돌리기 도구는 없습니다. 필요하면 사용자에게 엔진 화면에서 하라고 알립니다.
- 사실을 지어내 본문에 보태지 않습니다. 원문에 없는 수치와 이름은 엔진이 막습니다.
- 실패하면 답의 `code` 를 봅니다. `unconfigured` 는 주소와 토큰이 없다는 뜻입니다. `denied` 는 토큰이 틀렸거나 기한이 지났다는 뜻입니다. `busy` 는 이미 돌고 있다는 뜻이니 기다립니다. `network` 는 엔진이 꺼져 있다는 뜻입니다.

## 설정

주소와 토큰은 환경 변수 `CONTENT_ENGINE_URL`, `CONTENT_ENGINE_TOKEN` 에서 읽고, 없으면 `~/.sheepcat/news.env` 에서 읽습니다. 토큰 값을 출력하거나 다른 곳에 적지 않습니다.
