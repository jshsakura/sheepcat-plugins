---
name: browser-check
description: 웹 화면을 고친 뒤 playwright MCP 로 실제로 열어 확인하는 차례입니다.
---

# 화면 확인

- 브라우저가 없다는 오류가 나면 `npx -y @playwright/mcp@0.0.87 install-browser chromium` 이 필요하다고 알립니다. 내려받는 양이 커서 먼저 물어봅니다.
- 화면을 연 뒤 `browser_snapshot` 으로 내용을, `browser_console_messages` 로 오류를 봅니다.
- 모바일은 `browser_resize` 로 폭 390 에서 한 번 더 봅니다.
- 매번 새 프로필로 열려 로그인이 남지 않습니다. 사용자의 비밀번호를 대신 입력하지 않습니다.
- 다 보면 `browser_close` 로 닫습니다.
