#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "feedparser==6.0.14",
#     "beautifulsoup4==4.15.0",
#     "lxml==6.2.1",
#     "httpx==0.29.0",
# ]
# ///
"""뉴스 데스크 MCP 서버다. 표준 입출력으로 JSON-RPC 를 한 줄에 하나씩 주고받는다.

uv 가 위에 적힌 판의 라이브러리를 갖춰서 돌린다. 실제 일은 news_desk.py 의 answer_for 가 한다. 도구의 답은 JSON 글 하나다.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import news_desk  # noqa: E402
from news_store import STATES  # noqa: E402

SERVER = {'name': 'news-desk', 'version': '0.2.2'}
DEFAULT_PROTOCOL = '2025-06-18'
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
TEXT, NUMBER, FLAG = {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}
SOURCE = {'type': 'string', 'description': 'news_sources 가 준 수집원 이름입니다. 예: pcgamer'}
ITEM_ID = {'type': 'integer', 'description': 'news_items 가 준 글 번호입니다.'}
STATE = {'type': 'string', 'enum': list(STATES), 'description': 'new 는 새로 모은 글, picked 는 올리기로 고른 글, skipped 는 넘긴 글, posted 는 고스트에 올린 글입니다.'}


def listed(item, description):
    return {'type': 'array', 'items': item, 'description': description}


def described(base, description):
    return {**base, 'description': description}


def tool(name, description, properties=None, required=()):
    schema = {'type': 'object', 'properties': properties or {}, 'required': list(required), 'additionalProperties': False}
    return {'name': name, 'description': description, 'inputSchema': schema}


TOOLS = {definition['name']: (command, definition) for command, definition in (
    ('sources', tool('news_sources', '수집원 목록입니다. 켜짐 여부, 마지막 수집 시각과 결과, 모아 둔 글 수와 아직 보지 않은 글 수를 줍니다.')),
    ('source_set', tool(
        'news_source_set', '수집원 하나를 켜거나 끕니다. 꺼 둔 수집원은 이름을 주지 않은 수집에서 빠집니다. 사용자가 바꾸라고 말한 것만 바꿉니다.',
        {'name': SOURCE, 'enabled': described(FLAG, '켤지입니다.')}, ['name', 'enabled'])),
    ('collect', tool(
        'news_collect', '지금 수집합니다. sources 를 주면 그 수집원만, 없으면 켜진 수집원을 모두 차례로 돕니다. 끝난 뒤에 수집원마다 새 글 수, 이미 있던 글 수, 실패 까닭을 줍니다. status 가 partial 이면 기사 쪽을 못 읽어 피드 요약만 담은 글이 있다는 뜻입니다. 수집원이 많으면 몇 분 걸립니다.',
        {'sources': listed(TEXT, 'news_sources 가 준 수집원 이름들입니다.'), 'limit': described(NUMBER, '수집원마다 볼 최근 글 수입니다. 기본 5, 최대 20 입니다.')})),
    ('items', tool(
        'news_items', '모아 둔 글 목록입니다. 새 글이 먼저 오고 한 쪽에 20개입니다. 본문은 싣지 않습니다.',
        {'state': STATE, 'source': SOURCE, 'search': described(TEXT, '제목에서 찾을 글입니다.'), 'page': described(NUMBER, '쪽 번호입니다. 1 부터 셉니다.')})),
    ('item', tool(
        'news_item', '글 하나를 마크다운 본문까지 보여 줍니다. 본문은 한 번에 20,000자까지 싣습니다. body_clipped 가 true 면 offset 을 늘려 이어서 읽습니다.',
        {'id': ITEM_ID, 'offset': described(NUMBER, '본문을 읽기 시작할 글자 자리입니다. 기본은 0 입니다.')}, ['id'])),
    ('mark', tool(
        'news_mark', '글의 상태를 바꿉니다. 고스트에 초안을 올린 뒤에는 state 를 posted 로 하고 ghost_id 와 ghost_url 을 함께 적습니다.',
        {'id': ITEM_ID, 'state': STATE, 'note': described(TEXT, '고르거나 넘긴 까닭 같은 짧은 메모입니다.'),
         'ghost_id': described(TEXT, 'ghost_draft 가 준 글 번호입니다.'), 'ghost_url': described(TEXT, 'ghost_draft 가 준 미리보기 주소입니다.')}, ['id', 'state'])),
    ('runs', tool(
        'news_runs', '최근 수집 기록입니다. 실패한 것은 error 에 까닭이 있습니다.',
        {'source': SOURCE, 'limit': described(NUMBER, '기본 20, 최대 50 입니다.')})),
)}


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def call_tool(params, environ, answer=news_desk.answer_for):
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
