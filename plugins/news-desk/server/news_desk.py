"""콘텐츠 엔진의 뉴스 일을 시키는 동작들이다. 수집기 보기와 설정, 수집 실행, 모은 글 보기, 번역, 초안 고치기, 발행, 배치 보기를 한다.

엔진의 HTTP API 를 그대로 부른다. 내보낼지 말지는 엔진의 발행 명세가 정하고, 여기서는 따로 판정하지 않는다.
주소와 토큰은 환경(CONTENT_ENGINE_URL, CONTENT_ENGINE_TOKEN)에서 읽고 없으면 ~/.sheepcat/news.env 에서 읽는다.
지우기와 발행 되돌리기는 두지 않는다. MCP 서버(news_mcp.py)가 이 파일의 answer_for 를 부른다.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ENV_FILE = Path.home() / '.sheepcat' / 'news.env'
ENV_NAMES = ('CONTENT_ENGINE_URL', 'CONTENT_ENGINE_TOKEN')
URL_SCHEMES = ('https://', 'http://')
TIMEOUT_SECONDS = 60
PUBLISH_TIMEOUT_SECONDS = 240
PAGE_ROWS = 20
MAX_DRAFT_ROWS = 30
MAX_IDS = 20
MAX_COLLECT = 50
MAX_PIPELINE = 20
MAX_RUNS = 50
BODY_CHARS = 8000
MAX_BODY_CHARS = 200_000
TITLE_CHARS = 255
EXCERPT_CHARS = 300
NOTE_CHARS = 300
DIAGNOSTICS_CHARS = 3000
MAX_TAGS = 8
NAME_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$')
DRAFT_STATES = ('working', 'registered', 'collected', 'translating', 'draft', 'published')
ITEM_TYPES = ('post', 'youtube_trend', 'trend_post')
PIPELINE_ENDS = ('draft', 'queue', 'published')
CODE_OF_STATUS = {400: 'bad_input', 401: 'denied', 403: 'denied', 404: 'not_found', 409: 'busy', 422: 'bad_input'}


class Refusal(Exception):
    """하지 않은 까닭이다. code 는 답의 code 칸에 그대로 실린다."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def read_env_file(path):
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return {}
    pairs = (line.split('=', 1) for line in lines if '=' in line and not line.lstrip().startswith('#'))
    return {name.strip(): value.strip().strip('"\'') for name, value in pairs}


def settings_of(environ, env_file=ENV_FILE):
    """(주소, 토큰) 이다. 없거나 모양이 틀리면 Refusal 이다."""
    saved = read_env_file(env_file)
    base_url, token = ((environ.get(name) or saved.get(name) or '').strip() for name in ENV_NAMES)
    if not base_url.startswith(URL_SCHEMES) or not token or any(mark.isspace() for mark in token):
        raise Refusal('unconfigured', '콘텐츠 엔진 주소와 토큰이 설정되지 않았거나 모양이 틀렸습니다.')
    return base_url.rstrip('/'), token


def http_send(method, url, headers, body, timeout=TIMEOUT_SECONDS):
    """(상태, JSON 본문) 이다. 본문이 JSON 이 아니면 본문은 None 이다."""
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


def detail_of(payload):
    """엔진이 적어 보낸 거절 까닭이다. 없으면 빈 글이다."""
    detail = payload.get('detail') if isinstance(payload, dict) else None
    if isinstance(detail, list):
        detail = ', '.join(str(part.get('msg', '')) for part in detail if isinstance(part, dict))
    return clip(detail, NOTE_CHARS) if isinstance(detail, str) else ''


class Engine:
    """엔진 API 를 부르는 자리다. 실패는 모두 Refusal 로 바꾼다."""

    def __init__(self, settings, send=http_send):
        self.base_url, self.token = settings
        self.send = send

    def call(self, method, path, query=None, body=None, timeout=TIMEOUT_SECONDS):
        url = self.base_url + path
        if query:
            url += '?' + urllib.parse.urlencode(query)
        headers = {'Authorization': f'Bearer {self.token}', 'Accept': 'application/json', 'Content-Type': 'application/json'}
        try:
            status, payload = self.send(method, url, headers, body, timeout)
        except OSError:
            raise Refusal('network', '콘텐츠 엔진에 닿지 못했습니다.') from None
        if 200 <= status < 300 and payload is not None:
            return payload
        code = CODE_OF_STATUS.get(status, 'upstream')
        raise Refusal(code, detail_of(payload) or f'콘텐츠 엔진이 {status} 로 답했습니다.')


def clip(text, limit):
    text = text if isinstance(text, str) else ''
    return text if len(text) <= limit else text[:limit - 1] + '…'


def pick(row, names):
    return {name: row.get(name) for name in names}


def name_of(params, key, required=True):
    raw = params.get(key)
    if raw in (None, '') and not required:
        return None
    if not isinstance(raw, str) or not NAME_PATTERN.match(raw):
        raise Refusal('bad_input', f'{key} 는 영문자, 숫자, - _ . : 로 된 이름이어야 합니다.')
    return raw


def number_of(params, key, default, low, high):
    raw = params.get(key, default)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or not low <= raw <= high:
        raise Refusal('bad_input', f'{key} 는 {low} 에서 {high} 사이의 정수여야 합니다.')
    return raw


def id_of(params, key='id'):
    raw = params.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise Refusal('bad_input', f'{key} 는 글 번호여야 합니다.')
    return raw


def flag_of(params, key):
    raw = params.get(key)
    if raw is not None and not isinstance(raw, bool):
        raise Refusal('bad_input', f'{key} 는 true 나 false 여야 합니다.')
    return raw


def text_of(params, key, limit):
    raw = params.get(key)
    if raw is None:
        return None
    if not isinstance(raw, str) or not raw.strip() or len(raw) > limit:
        raise Refusal('bad_input', f'{key} 는 비어 있지 않은 {limit}자 이하의 글이어야 합니다.')
    return raw.strip()


def choice_of(params, key, allowed, default=None):
    raw = params.get(key, default)
    if raw is not None and raw not in allowed:
        raise Refusal('bad_input', f"{key} 는 {', '.join(allowed)} 가운데 하나여야 합니다.")
    return raw


def ids_of(params, key):
    raw = params.get(key)
    numbers = raw if isinstance(raw, list) else []
    if not numbers or len(numbers) > MAX_IDS or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in numbers):
        raise Refusal('bad_input', f'{key} 는 글 번호 1개에서 {MAX_IDS}개의 목록이어야 합니다.')
    return numbers


def names_of(params, key):
    raw = params.get(key)
    names = raw if isinstance(raw, list) else []
    if not names or len(names) > MAX_IDS or any(not isinstance(n, str) or not NAME_PATTERN.match(n) for n in names):
        raise Refusal('bad_input', f'{key} 는 수집기 이름 1개에서 {MAX_IDS}개의 목록이어야 합니다.')
    return names


def filled(pairs):
    return {key: value for key, value in pairs.items() if value is not None}


def draft_row(draft):
    return {
        'id': draft.get('id'),
        'title': clip(draft.get('translated_title') or draft.get('original_title'), TITLE_CHARS),
        'source': draft.get('source_name'),
        'status': draft.get('status'),
        'progress': draft.get('translation_progress'),
        'error': clip(draft.get('translation_error'), NOTE_CHARS) or None,
        'ghost_url': draft.get('ghost_url'),
        'created_at': draft.get('created_at'),
        'translated_at': draft.get('translated_at'),
    }


def show_status(engine, params):
    jobs = engine.call('GET', '/api/automation/jobs')
    intake = engine.call('GET', '/api/automation/intake', {'hours': 24, 'limit': 1})
    return {
        **pick(jobs, ('worker_online', 'runs_24h', 'failures_24h', 'silent_collectors')),
        'stale_roles': jobs.get('stale_roles') or [],
        'collected_24h': intake.get('total'),
        'by_source': [pick(row, ('source', 'count', 'last_collected_at')) for row in intake.get('sources') or []],
        'failed_collectors': (intake.get('failed_collectors') or [])[:PAGE_ROWS],
    }


def show_sources(engine, params):
    category = name_of(params, 'category', required=False)
    schedules = engine.call('GET', '/api/automation/collectors')
    states = {row.get('name'): row for row in engine.call('GET', '/api/collectors')}
    auto = engine.call('GET', '/api/blog/pipeline/auto-status')
    rows = []
    for schedule in schedules.get('collectors') or []:
        name, state = schedule.get('name'), states.get(schedule.get('name'), {})
        if category and schedule.get('category') != category:
            continue
        rows.append({
            'name': name, 'category': schedule.get('category'), 'enabled': schedule.get('enabled'),
            'cron': schedule.get('cron_expression'), 'applied': schedule.get('applied'),
            'last_run': state.get('last_run'), 'last_status': state.get('last_status'),
            'collected': state.get('items_collected'), 'running': state.get('is_running'),
            'auto_pipeline': (auto.get(name) or {}).get('enabled'),
        })
    return {'sources': rows, 'beat_last_seen': schedules.get('beat_last_seen')}


def set_source(engine, params):
    name = name_of(params, 'name')
    enabled, auto_pipeline = flag_of(params, 'enabled'), flag_of(params, 'auto_pipeline')
    cron = text_of(params, 'cron', 100)
    if enabled is None and cron is None and auto_pipeline is None:
        raise Refusal('bad_input', 'enabled, cron, auto_pipeline 가운데 바꿀 것을 하나 이상 주어야 합니다.')
    changed = {'name': name}
    if enabled is not None or cron is not None:
        if enabled is None:
            schedules = engine.call('GET', '/api/automation/collectors').get('collectors') or []
            enabled = next((row.get('enabled') for row in schedules if row.get('name') == name), None)
            if enabled is None:
                raise Refusal('not_found', f'알 수 없는 수집기입니다: {name}')
        row = engine.call('PUT', f'/api/automation/collectors/{name}', body=filled({'enabled': enabled, 'cron_expression': cron}))
        changed.update(enabled=row.get('enabled'), cron=row.get('cron_expression'), applied=row.get('applied'))
    if auto_pipeline is not None:
        row = engine.call('PUT', '/api/blog/pipeline/auto-toggle', body={'collector_name': name, 'enabled': auto_pipeline})
        changed['auto_pipeline'] = row.get('auto_pipeline_enabled')
    return changed


def collect(engine, params):
    name = name_of(params, 'name', required=False)
    body = filled({'limit': number_of(params, 'limit', None, 1, MAX_COLLECT)})
    if name:
        return pick(engine.call('POST', f'/api/collectors/{name}/run', body=body), ('collector', 'message', 'started_at'))
    return pick(engine.call('POST', '/api/collectors/run-all', body=body), ('started', 'skipped_due_to_daily_limit', 'message'))


def show_items(engine, params):
    query = filled({
        'search': text_of(params, 'search', 100), 'post_source': name_of(params, 'source', required=False),
        'post_category': name_of(params, 'category', required=False),
        'page': number_of(params, 'page', 1, 1, 10_000), 'page_size': PAGE_ROWS,
    })
    page = engine.call('GET', '/api/blog/sources', query)
    rows = [
        {**pick(row, ('id', 'type', 'source', 'url', 'score', 'comments_count', 'published_at', 'collected_at')),
         'title': clip(row.get('title'), TITLE_CHARS), 'drafted': row.get('is_selected')}
        for row in page.get('items') or []
    ]
    return {'items': rows, **pick(page, ('total', 'page', 'total_pages'))}


def exclude_item(engine, params):
    restore = flag_of(params, 'restore')
    body = filled({
        'type': choice_of(params, 'type', ITEM_TYPES, 'post'), 'id': id_of(params),
        'reason': text_of(params, 'reason', NOTE_CHARS),
    })
    engine.call('POST', '/api/blog/sources/unexclude' if restore else '/api/blog/sources/exclude', body=body)
    return {'id': body['id'], 'type': body['type'], 'excluded': not restore}


def show_flow(engine, params):
    page = engine.call('GET', '/api/automation/content-flow/news', {'page': number_of(params, 'page', 1, 1, 10_000), 'limit': PAGE_ROWS})
    names = ('source_id', 'source_name', 'stage', 'draft_id', 'draft_status', 'ghost_url', 'collected_at', 'translated_at', 'publish_at', 'published_at')
    rows = [
        {**pick(row, names), 'title': clip(row.get('draft_title') or row.get('source_title'), TITLE_CHARS), 'error': clip(row.get('error'), NOTE_CHARS) or None}
        for row in page.get('items') or []
    ]
    return {'items': rows, **pick(page, ('total', 'page'))}


def translate_ids(engine, draft_ids):
    return pick(engine.call('POST', '/api/blog/drafts/batch-translate', body={'draft_ids': draft_ids}), ('draft_count', 'status', 'task_id'))


def make_drafts(engine, params):
    item_type = choice_of(params, 'type', ITEM_TYPES, 'post')
    sources = [{'type': item_type, 'id': item_id} for item_id in ids_of(params, 'ids')]
    made = engine.call('POST', '/api/blog/drafts/from-sources', body={'sources': sources})
    drafts = [draft_row(draft) for draft in made.get('drafts') or []]
    answer = {'created_count': made.get('created_count'), 'drafts': drafts}
    if flag_of(params, 'translate') and drafts:
        answer['translation'] = translate_ids(engine, [draft['id'] for draft in drafts])
    return answer


def translate(engine, params):
    return translate_ids(engine, ids_of(params, 'draft_ids'))


def retry_failed(engine, params):
    return pick(engine.call('POST', '/api/blog/drafts/retry-failed'), ('draft_count', 'status', 'task_id'))


def show_drafts(engine, params):
    query = filled({
        'status': choice_of(params, 'status', DRAFT_STATES), 'post_category': name_of(params, 'category', required=False),
        'limit': number_of(params, 'limit', 15, 1, MAX_DRAFT_ROWS), 'offset': number_of(params, 'offset', 0, 0, 1_000_000),
    })
    return {'drafts': [draft_row(draft) for draft in engine.call('GET', '/api/blog/drafts', query)]}


def diagnostics_of(draft):
    """편집 검사 결과다. 크면 칸 이름만 준다."""
    found = draft.get('editorial_diagnostics')
    if not isinstance(found, dict):
        return None
    return found if len(json.dumps(found, ensure_ascii=False)) <= DIAGNOSTICS_CHARS else {'keys': sorted(found)}


def show_draft(engine, params):
    draft = engine.call('GET', f'/api/blog/drafts/{id_of(params)}')
    body = draft.get('translated_content') or ''
    return {
        **draft_row(draft),
        **pick(draft, ('original_title', 'original_url', 'tags', 'score')),
        'excerpt': draft.get('translated_excerpt'),
        'body': clip(body, BODY_CHARS), 'body_chars': len(body),
        'diagnostics': diagnostics_of(draft),
    }


def tags_of(params):
    raw = params.get('tags')
    if raw is None:
        return None
    if not isinstance(raw, list) or len(raw) > MAX_TAGS or any(not isinstance(tag, str) or not tag.strip() for tag in raw):
        raise Refusal('bad_input', f'tags 는 글 {MAX_TAGS}개 이하의 목록이어야 합니다.')
    return [tag.strip() for tag in raw]


def edit_draft(engine, params):
    draft_id = id_of(params)
    body = filled({
        'translated_title': text_of(params, 'title', TITLE_CHARS), 'translated_content': text_of(params, 'body', MAX_BODY_CHARS),
        'translated_excerpt': text_of(params, 'excerpt', EXCERPT_CHARS), 'tags': tags_of(params),
        'publish_at': text_of(params, 'publish_at', 40),
    })
    if not body:
        raise Refusal('bad_input', 'title, body, excerpt, tags, publish_at 가운데 바꿀 것을 하나 이상 주어야 합니다.')
    return draft_row(engine.call('PUT', f'/api/blog/drafts/{draft_id}', body=body))


def publish(engine, params):
    draft_id = id_of(params)
    status = 'published' if flag_of(params, 'public') else 'draft'
    sent = engine.call('POST', f'/api/blog/drafts/{draft_id}/publish', {'status': status}, timeout=PUBLISH_TIMEOUT_SECONDS)
    return {**pick(sent, ('draft_id', 'ghost_post_id', 'ghost_url', 'status')), 'public': status == 'published'}


def run_pipeline(engine, params):
    body = filled({
        'sources': names_of(params, 'sources'), 'limit': number_of(params, 'limit', None, 1, MAX_PIPELINE),
        'publish_status': choice_of(params, 'end', PIPELINE_ENDS, 'draft'),
    })
    return {**pick(engine.call('POST', '/api/blog/pipeline/run', body=body), ('pipeline_count', 'tasks', 'status')), 'end': body['publish_status']}


def run_row(run):
    return {**pick(run, ('job_key', 'job_label', 'status', 'trigger', 'started_at', 'duration_ms')), 'error': clip(run.get('error'), NOTE_CHARS) or None}


def show_jobs(engine, params):
    jobs = engine.call('GET', '/api/automation/jobs')
    rows = [
        {**pick(job, ('key', 'label', 'group_label', 'schedule_label', 'enabled', 'manual', 'running', 'kill_switch', 'next_run_at')),
         'last_status': (job.get('last_run') or {}).get('status'), 'last_started_at': (job.get('last_run') or {}).get('started_at')}
        for job in jobs.get('jobs') or []
    ]
    return {'jobs': rows, 'worker_online': jobs.get('worker_online')}


def run_job(engine, params):
    return pick(engine.call('POST', f"/api/automation/jobs/{name_of(params, 'key')}/run"), ('job', 'label', 'task_id'))


def show_runs(engine, params):
    query = filled({
        'limit': number_of(params, 'limit', PAGE_ROWS, 1, MAX_RUNS), 'status': name_of(params, 'status', required=False),
        'job_key': name_of(params, 'job_key', required=False),
    })
    return {'runs': [run_row(run) for run in engine.call('GET', '/api/automation/runs', query)]}


COMMANDS = {
    'status': show_status, 'sources': show_sources, 'source_set': set_source, 'collect': collect,
    'items': show_items, 'exclude': exclude_item, 'flow': show_flow, 'make_drafts': make_drafts,
    'translate': translate, 'retry_failed': retry_failed, 'drafts': show_drafts, 'draft': show_draft,
    'draft_edit': edit_draft, 'publish': publish, 'pipeline': run_pipeline, 'jobs': show_jobs,
    'job_run': run_job, 'runs': show_runs,
}


def answer_for(command, params, environ, send=http_send, env_file=ENV_FILE):
    """명령 하나의 답이다. 실패해도 예외를 내지 않고 ok 가 false 인 답을 준다."""
    try:
        return {'ok': True, **COMMANDS[command](Engine(settings_of(environ, env_file), send), params)}
    except Refusal as refusal:
        return {'ok': False, 'code': refusal.code, 'error': str(refusal)}
