#!/usr/bin/env python3
"""뉴스 데스크 MCP 서버다. 표준 입출력으로 JSON-RPC 를 한 줄에 하나씩 주고받는다. 파이썬 기본 라이브러리만 쓴다.

실제 일은 news_desk.py 의 answer_for 가 한다. 도구의 답은 JSON 글 하나다.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import news_desk  # noqa: E402

SERVER = {'name': 'news-desk', 'version': '0.1.0'}
DEFAULT_PROTOCOL = '2025-06-18'
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
TEXT, NUMBER, FLAG = {'type': 'string'}, {'type': 'integer'}, {'type': 'boolean'}
SOURCE = {'type': 'string', 'description': 'news_sources 가 준 수집기 이름입니다. 예: ign'}
CATEGORY = {'type': 'string', 'description': '갈래입니다. game-news, free-games, community 가운데 하나입니다.'}
DRAFT_ID = {'type': 'integer', 'description': 'news_drafts 나 news_flow 가 준 초안 번호입니다.'}
PAGE = {'type': 'integer', 'description': '쪽 번호입니다. 1 부터 셉니다.'}


def listed(item, description):
    return {'type': 'array', 'items': item, 'description': description}


def described(base, description):
    return {**base, 'description': description}


def tool(name, description, properties=None, required=()):
    schema = {'type': 'object', 'properties': properties or {}, 'required': list(required), 'additionalProperties': False}
    return {'name': name, 'description': description, 'inputSchema': schema}


TOOLS = {definition['name']: (command, definition) for command, definition in (
    ('status', tool('news_status', '뉴스 공장의 지금 상태입니다. 워커가 살아 있는지, 하루 동안 돈 배치와 실패 수, 수집원마다 모은 글 수를 줍니다.')),
    ('sources', tool('news_sources', '수집기 목록과 설정입니다. 켜짐 여부, cron 주기, 마지막 실행과 모은 수, 자동 번역 발행 여부를 줍니다.', {'category': CATEGORY})),
    ('source_set', tool(
        'news_source_set', '수집기 하나의 설정을 바꿉니다. 자동 수집 켜고 끄기, cron 주기, 자동 번역 발행 켜고 끄기입니다. 사용자가 바꾸라고 말한 것만 바꿉니다.',
        {'name': SOURCE, 'enabled': described(FLAG, '자동 수집을 켤지입니다.'), 'cron': described(TEXT, '다섯 칸 cron 식입니다. 예: */30 * * * *'),
         'auto_pipeline': described(FLAG, '모은 글을 저절로 번역해 발행 대기열에 넣을지입니다.')}, ['name'])),
    ('collect', tool(
        'news_collect', '수집을 지금 돌립니다. name 을 주면 그 수집기만, 없으면 커뮤니티 수집기 전체를 돌립니다. 결과는 조금 뒤 news_items 로 봅니다.',
        {'name': SOURCE, 'limit': described(NUMBER, '모을 글 수입니다. 기본은 5 입니다.')})),
    ('items', tool(
        'news_items', '모아 둔 원문 글 목록입니다. 한 쪽에 20개입니다.',
        {'search': described(TEXT, '제목에서 찾을 글입니다.'), 'source': SOURCE, 'category': CATEGORY, 'page': PAGE})),
    ('exclude', tool(
        'news_exclude', '모은 글 하나를 번역 대상에서 뺍니다. restore 가 true 면 다시 넣습니다.',
        {'id': described(NUMBER, 'news_items 가 준 글 번호입니다.'), 'type': {'type': 'string', 'enum': list(news_desk.ITEM_TYPES)},
         'reason': TEXT, 'restore': FLAG}, ['id'])),
    ('flow', tool('news_flow', '게임 뉴스가 수집에서 발행까지 어디에 와 있는지 글마다 보여 줍니다. 막힌 글은 error 에 까닭이 있습니다.', {'page': PAGE})),
    ('make_drafts', tool(
        'news_make_drafts', '모은 글을 골라 초안으로 만듭니다. translate 가 true 면 곧바로 번역을 겁니다.',
        {'ids': listed(NUMBER, 'news_items 가 준 글 번호들입니다.'), 'type': {'type': 'string', 'enum': list(news_desk.ITEM_TYPES)}, 'translate': FLAG}, ['ids'])),
    ('translate', tool('news_translate', '초안을 번역 대기열에 넣습니다. 번역은 몇 분 걸리니 news_drafts 로 진행을 봅니다.', {'draft_ids': listed(NUMBER, '초안 번호들입니다.')}, ['draft_ids'])),
    ('retry_failed', tool('news_retry_failed', '번역에 실패한 초안을 모두 다시 번역 대기열에 넣습니다.')),
    ('drafts', tool(
        'news_drafts', '초안 목록입니다. 본문은 싣지 않습니다.',
        {'status': {'type': 'string', 'enum': list(news_desk.DRAFT_STATES), 'description': 'working 은 작업 중인 것, registered 는 고스트에 올라간 것입니다.'},
         'category': CATEGORY, 'limit': described(NUMBER, '기본 15, 최대 30 입니다.'), 'offset': NUMBER})),
    ('draft', tool('news_draft', '초안 하나를 번역 본문과 검사 결과까지 보여 줍니다. 본문은 앞 8,000자만 싣습니다.', {'id': DRAFT_ID}, ['id'])),
    ('draft_edit', tool(
        'news_draft_edit', '초안의 번역 제목, 본문, 요약, 태그, 예약 시각을 고칩니다. 이미 고스트에 나간 글이면 고스트의 글도 함께 바뀝니다.',
        {'id': DRAFT_ID, 'title': TEXT, 'body': described(TEXT, '번역 본문 전체입니다. 일부만 주면 나머지가 사라집니다.'), 'excerpt': TEXT,
         'tags': listed(TEXT, '태그 목록입니다.'), 'publish_at': described(TEXT, '시간대가 붙은 예약 시각입니다. 예: 2026-12-27T09:00:00+09:00')}, ['id'])),
    ('publish', tool(
        'news_publish', '번역된 초안을 고스트로 보냅니다. 기본은 독자에게 보이지 않는 고스트 초안입니다. public 이 true 면 바로 공개합니다. 공개는 사용자가 이 대화에서 발행하라고 분명히 말한 뒤에만 합니다.',
        {'id': DRAFT_ID, 'public': described(FLAG, 'true 면 독자에게 바로 공개합니다.')}, ['id'])),
    ('pipeline', tool(
        'news_pipeline', '수집원을 골라 번역에서 발행까지 한 번에 돌립니다. end 는 끝나는 자리입니다. draft 는 고스트 초안, queue 는 발행 간격을 지키는 예약, published 는 바로 공개입니다. queue 와 published 는 사용자가 분명히 말한 뒤에만 씁니다.',
        {'sources': listed(TEXT, '수집기 이름들입니다.'), 'limit': described(NUMBER, '처리할 글 수입니다. 기본 10, 최대 20 입니다.'),
         'end': {'type': 'string', 'enum': list(news_desk.PIPELINE_ENDS)}}, ['sources'])),
    ('jobs', tool('news_jobs', '예약된 배치 목록입니다. 주기, 켜짐 여부, 마지막 결과, 다음 실행 시각을 줍니다.')),
    ('job_run', tool('news_job_run', '배치 하나를 지금 돌립니다. 예약 실행과 같은 인자로 돕니다.', {'key': described(TEXT, 'news_jobs 가 준 key 입니다.')}, ['key'])),
    ('runs', tool(
        'news_runs', '최근 배치 실행 기록입니다. 실패한 것은 error 에 까닭이 있습니다.',
        {'limit': NUMBER, 'status': described(TEXT, '예: failure, success'), 'job_key': TEXT})),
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
