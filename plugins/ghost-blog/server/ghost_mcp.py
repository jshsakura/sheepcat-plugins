#!/usr/bin/env python3
"""고스트 블로그 MCP 서버다. 표준 입출력으로 JSON-RPC 를 한 줄에 하나씩 주고받는다. 파이썬 기본 라이브러리만 쓴다.

도구는 다섯이고 실제 일은 ghost_post.py 의 answer_for 가 한다. 도구의 답은 JSON 글 하나다.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ghost_post  # noqa: E402

SERVER = {'name': 'ghost-blog', 'version': '0.1.0'}
DEFAULT_PROTOCOL = '2025-06-18'
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
ID = {'type': 'string', 'description': 'ghost_draft 나 ghost_my_drafts 가 준 글 번호입니다.'}
BODY = {'type': 'string', 'description': '마크다운 본문입니다. 제목은 넣지 않고 소제목은 ## 부터 씁니다.'}


def tool(name, description, properties, required):
    schema = {'type': 'object', 'properties': properties, 'required': required, 'additionalProperties': False}
    return {'name': name, 'description': description, 'inputSchema': schema}


TOOLS = {
    'ghost_draft': ('draft', tool(
        'ghost_draft', '고스트 블로그에 초안을 만듭니다. 독자에게는 보이지 않습니다. 답의 url 은 미리보기 주소입니다.',
        {'title': {'type': 'string'}, 'body': BODY, 'tags': {'type': 'string', 'description': '쉼표로 나눈 태그입니다.'}, 'excerpt': {'type': 'string', 'description': '목록에 보일 요약입니다.'}},
        ['title', 'body'])),
    'ghost_revise': ('revise', tool(
        'ghost_revise', '이 플러그인이 만든 글의 본문을 통째로 바꿉니다. 이미 나간 글과 사람이 쓴 글은 거절합니다.',
        {'id': ID, 'body': BODY, 'title': {'type': 'string'}}, ['id', 'body'])),
    'ghost_publish': ('publish', tool(
        'ghost_publish', '이 플러그인이 만든 글을 지금 독자에게 공개합니다. 사용자가 이 대화에서 발행하라고 분명히 말한 뒤에만 부릅니다.',
        {'id': ID}, ['id'])),
    'ghost_schedule': ('schedule', tool(
        'ghost_schedule', '이 플러그인이 만든 초안을 정한 시각에 공개되게 예약합니다. 사용자가 예약하라고 분명히 말한 뒤에만 부릅니다.',
        {'id': ID, 'at': {'type': 'string', 'description': '시간대가 붙은 시각입니다. 예: 2026-12-27T09:00:00+09:00'}}, ['id', 'at'])),
    'ghost_my_drafts': ('mine', tool(
        'ghost_my_drafts', '이 플러그인이 만들고 아직 내보내지 않은 초안을 보여 줍니다.', {}, [])),
}


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def call_tool(params, environ, answer=ghost_post.answer_for):
    name = params.get('name') if isinstance(params, dict) else None
    if name not in TOOLS:
        raise RpcError(INVALID_PARAMS, f'모르는 도구입니다: {name}')
    arguments = params.get('arguments') if isinstance(params.get('arguments'), dict) else {}
    result = answer(TOOLS[name][0], arguments, environ)
    return {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}], 'isError': not result['ok']}


def result_for(method, params, environ):
    if method == 'initialize':
        asked = params.get('protocolVersion') if isinstance(params, dict) else None
        return {'protocolVersion': asked or DEFAULT_PROTOCOL, 'capabilities': {'tools': {}}, 'serverInfo': SERVER}
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return {'tools': [definition for _, definition in TOOLS.values()]}
    if method == 'tools/call':
        return call_tool(params, environ)
    raise RpcError(METHOD_NOT_FOUND, f'모르는 요청입니다: {method}')


def reply_to(message, environ):
    """요청 하나의 답이다. 알림(id 없음)이면 None 이다."""
    if not isinstance(message, dict) or 'id' not in message:
        return None
    base = {'jsonrpc': '2.0', 'id': message['id']}
    try:
        return {**base, 'result': result_for(message.get('method'), message.get('params') or {}, environ)}
    except RpcError as error:
        return {**base, 'error': {'code': error.code, 'message': str(error)}}


def main():
    for line in sys.stdin:
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = reply_to(message, os.environ)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + '\n')
            sys.stdout.flush()


if __name__ == '__main__':
    main()
