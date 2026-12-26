"""뉴스 데스크의 동작들이다. 수집원 보기와 켜고 끄기, 수집, 모은 글 보기, 상태 바꾸기, 실행 기록 보기를 한다.

글은 이 플러그인이 직접 모아 SQLite 파일에 둔다. 번역은 에이전트가 하고, 고스트에 올리는 일은 ghost-blog 플러그인이 한다.
지우는 동작은 두지 않는다. MCP 서버(news_mcp.py)가 이 파일의 answer_for 를 부른다.
"""
import re
import sqlite3

from news_collect import collect, now_text
from news_sources import SOURCES
from news_store import STATES, Store, home_of

PAGE_ROWS = 20
DEFAULT_COLLECT = 5
MAX_COLLECT = 20
DEFAULT_RUNS = 20
MAX_RUNS = 50
BODY_CHARS = 20_000
SEARCH_CHARS = 100
NOTE_CHARS = 300
GHOST_ID_CHARS = 64
URL_CHARS = 500
MAX_PAGE = 10_000
URL_PATTERN = re.compile(r'^https?://\S+$')
GHOST_ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]+$')


class Refusal(Exception):
    """하지 않은 까닭이다. code 는 답의 code 칸에 그대로 실린다."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def bad_input(message):
    return Refusal('bad_input', message)


def source_of(params, key='source', required=True):
    raw = params.get(key)
    if raw in (None, '') and not required:
        return None
    if raw not in SOURCES:
        raise bad_input(f"{key} 는 news_sources 가 준 수집원 이름이어야 합니다. 예: {', '.join(list(SOURCES)[:3])}")
    return raw


def number_of(params, key, default, low, high):
    raw = params.get(key, default)
    if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
        raise bad_input(f'{key} 는 {low} 에서 {high} 사이의 정수여야 합니다.')
    return raw


def flag_of(params, key):
    raw = params.get(key)
    if not isinstance(raw, bool):
        raise bad_input(f'{key} 는 true 나 false 여야 합니다.')
    return raw


def text_of(params, key, limit, pattern=None):
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip() or len(raw) > limit or (pattern and not pattern.match(raw.strip())):
        raise bad_input(f'{key} 는 비어 있지 않은 {limit}자 이하의 글이어야 하고 모양이 맞아야 합니다.')
    return raw.strip()


def choice_of(params, key, allowed, required=False):
    raw = params.get(key)
    if (raw is None and required) or (raw is not None and raw not in allowed):
        raise bad_input(f"{key} 는 {', '.join(allowed)} 가운데 하나여야 합니다.")
    return raw


def sources_of(params):
    """수집할 수집원 이름들이다. 주지 않으면 None 이다."""
    raw = params.get('sources')
    if raw is None:
        return None
    if not isinstance(raw, list) or not raw or any(name not in SOURCES for name in raw):
        raise bad_input('sources 는 news_sources 가 준 수집원 이름의 목록이어야 합니다.')
    return list(dict.fromkeys(raw))


def is_enabled(settings, name):
    return settings.get(name, True)


def show_sources(store, params, fetch):
    settings, last_runs, counts = store.enabled_map(), store.last_runs(), store.counts()
    rows = []
    for name, source in SOURCES.items():
        last, states = last_runs.get(name) or {}, counts.get(name) or {}
        rows.append({
            'name': name, 'title': source['title'], 'enabled': is_enabled(settings, name),
            'last_run': last.get('started_at'), 'last_status': last.get('status'), 'last_new': last.get('new_count'), 'last_error': last.get('error'),
            'items': sum(states.values()), 'new_items': states.get('new', 0),
        })
    return {'sources': rows}


def set_source(store, params, fetch):
    name, enabled = source_of(params, 'name'), flag_of(params, 'enabled')
    store.set_enabled(name, enabled)
    return {'name': name, 'enabled': enabled}


def run_row(run):
    names = ('source', 'status', 'new_count', 'known_count', 'feed_only_count', 'code', 'error', 'started_at', 'finished_at')
    return {name: run.get(name) for name in names if run.get(name) is not None}


def run_collect(store, params, fetch):
    limit = number_of(params, 'limit', DEFAULT_COLLECT, 1, MAX_COLLECT)
    settings = store.enabled_map()
    names = sources_of(params) or [name for name in SOURCES if is_enabled(settings, name)]
    if not names:
        raise bad_input('켜진 수집원이 없습니다. news_source_set 으로 켜거나 sources 로 이름을 줍니다.')
    runs = collect([SOURCES[name] for name in names], limit, store, fetch)
    return {
        'results': [run_row(run) for run in runs],
        'new': sum(run['new_count'] for run in runs), 'known': sum(run['known_count'] for run in runs),
        'feed_only': sum(run['feed_only_count'] for run in runs),
        'failed': sum(run['status'] == 'error' for run in runs),
    }


def show_items(store, params, fetch):
    page = number_of(params, 'page', 1, 1, MAX_PAGE)
    filters = {
        'state': choice_of(params, 'state', STATES), 'source': source_of(params, required=False),
        'search': text_of(params, 'search', SEARCH_CHARS),
    }
    rows, total = store.items(filters, PAGE_ROWS, (page - 1) * PAGE_ROWS)
    return {'items': rows, 'total': total, 'page': page, 'total_pages': -(-total // PAGE_ROWS)}


def found_item(store, params):
    raw = params.get('id')
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise bad_input('id 는 news_items 가 준 글 번호여야 합니다.')
    item = store.item(raw)
    if item is None:
        raise Refusal('not_found', '그 번호의 글이 없습니다. news_items 가 준 번호를 씁니다.')
    return item


def show_item(store, params, fetch):
    item = found_item(store, params)
    body = item.pop('body')
    offset = number_of(params, 'offset', 0, 0, len(body))
    part = body[offset:offset + BODY_CHARS]
    return {**item, 'body': part, 'body_chars': len(body), 'body_offset': offset, 'body_clipped': offset + len(part) < len(body)}


def mark_item(store, params, fetch):
    item = found_item(store, params)
    changes = {
        'state': choice_of(params, 'state', STATES, required=True), 'note': text_of(params, 'note', NOTE_CHARS),
        'ghost_id': text_of(params, 'ghost_id', GHOST_ID_CHARS, GHOST_ID_PATTERN), 'ghost_url': text_of(params, 'ghost_url', URL_CHARS, URL_PATTERN),
    }
    given = {name: value for name, value in changes.items() if value is not None}
    store.mark(item['id'], {**given, 'marked_at': now_text()})
    marked = store.item(item['id'])
    return {name: marked[name] for name in ('id', 'title', 'state', 'note', 'ghost_id', 'ghost_url', 'marked_at')}


def show_runs(store, params, fetch):
    limit = number_of(params, 'limit', DEFAULT_RUNS, 1, MAX_RUNS)
    return {'runs': [run_row(run) for run in store.runs(source_of(params, required=False), limit)]}


COMMANDS = {
    'sources': show_sources, 'source_set': set_source, 'collect': run_collect, 'items': show_items,
    'item': show_item, 'mark': mark_item, 'runs': show_runs,
}


def answer_for(command, params, environ, fetch=None):
    """명령 하나의 답이다. 실패해도 예외를 내지 않고 ok 가 false 인 답을 준다."""
    try:
        return {'ok': True, **COMMANDS[command](Store(home_of(environ)), params, fetch)}
    except Refusal as refusal:
        return {'ok': False, 'code': refusal.code, 'error': str(refusal)}
    except (sqlite3.Error, OSError) as error:
        return {'ok': False, 'code': 'storage', 'error': f'저장소를 읽거나 쓰지 못했습니다. ({type(error).__name__})'}
