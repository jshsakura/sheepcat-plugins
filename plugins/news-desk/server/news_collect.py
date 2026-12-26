"""수집원을 차례로 돌며 새 글을 저장소에 넣는다. 한 번에 한 요청만 보내고, 같은 호스트에는 사이를 둔다.

사이트가 봇 차단으로 막으면 FlareSolverr 에 한 번 맡긴다. 주소는 환경(FLARESOLVERR_URL)에서 읽고, 없으면 SheepCat 설정 화면이 적어 둔 ~/.sheepcat/scrape.env 에서 읽는다. 둘 다 없으면 막힌 그대로 둔다.
"""
import html
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from news_extract import extract_article, parse_feed, prune_outside_blocks, text_length
from news_markdown import to_markdown
from news_sources import entry_id

USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
HEADERS = {
    'User-Agent': USER_AGENT,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}
TIMEOUT_SECONDS = 30
SOLVER_ENV = 'FLARESOLVERR_URL'
SOLVER_FILE = Path.home() / '.sheepcat' / 'scrape.env'
SOLVER_WAIT_MS = 60_000
SOLVER_TIMEOUT_SECONDS = 75
BLOCKED_STATUSES = (403, 429, 503)
HOST_PAUSE_SECONDS = 0.3
MIN_ARTICLE_CHARS = 200
RICH_FEED_CHARS = 1500
ERROR_CHARS = 300


class FetchError(Exception):
    """받아 오지 못한 까닭이다. code 는 답의 code 칸에 그대로 실린다."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Solver:
    """막힌 주소를 FlareSolverr 로 받는다. 닿지 못하면 꺼진 것으로 보고 이번 수집에서는 더 부르지 않는다."""

    def __init__(self, client, base_url):
        self.client = client
        self.endpoint = base_url.rstrip('/') + '/v1' if base_url else ''

    def __call__(self, url):
        """쪽의 글자다. 받지 못하면 None 이다."""
        if not self.endpoint:
            return None
        try:
            reply = self.client.post(self.endpoint, json={'cmd': 'request.get', 'url': url, 'maxTimeout': SOLVER_WAIT_MS}, timeout=SOLVER_TIMEOUT_SECONDS)
            solution = reply.json().get('solution') or {}
        except httpx.TransportError:
            self.endpoint = ''
            return None
        except (httpx.HTTPError, ValueError, AttributeError):
            return None
        page = solution.get('response')
        return page if isinstance(page, str) and page and int(solution.get('status') or 0) < 400 else None


class Fetcher:
    """주소 하나의 글자를 받아 온다. 같은 호스트에 잇달아 보낼 때는 사이를 둔다."""

    def __init__(self, solver_url='', transport=None):
        self.client = httpx.Client(headers=HEADERS, timeout=TIMEOUT_SECONDS, follow_redirects=True, transport=transport)
        self.solve = Solver(self.client, solver_url)
        self.last_sent = {}

    def wait_for(self, host):
        since = time.monotonic() - self.last_sent.get(host, float('-inf'))
        if since < HOST_PAUSE_SECONDS:
            time.sleep(HOST_PAUSE_SECONDS - since)

    def __call__(self, url):
        host = urlsplit(url).netloc
        self.wait_for(host)
        try:
            response = self.client.get(url)
        except httpx.HTTPError as error:
            raise FetchError('network', f'{host} 에 닿지 못했습니다. ({type(error).__name__})') from None
        finally:
            self.last_sent[host] = time.monotonic()
        if response.status_code < 400:
            return response.text
        solved = self.solve(url) if response.status_code in BLOCKED_STATUSES else None
        if solved is None:
            raise FetchError('upstream', f'{host} 이(가) {response.status_code} 로 답했습니다.')
        return solved

    def close(self):
        self.client.close()


def now_text():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


class Pages:
    """기사 쪽을 받는다. 못 받으면 빈 글을 주고 까닭을 적어 둔다. 그 글은 피드 본문으로 남는다."""

    def __init__(self, fetch):
        self.fetch = fetch
        self.failures = []

    def __call__(self, url):
        try:
            return self.fetch(url)
        except FetchError as error:
            self.failures.append(error)
            return ''


def with_lead_image(content, thumbnail, title):
    """본문에 사진이 하나도 없으면 대표 사진을 맨 앞에 둔다."""
    if not content or not thumbnail or '<img' in content:
        return content
    return f'<figure><img src="{html.escape(thumbnail, quote=True)}" alt="{html.escape(title, quote=True)}"/></figure>{content}'


def best_content(source, entry, pages):
    """(주소, 본문, 대표 사진, 기사 쪽을 보고도 피드 본문을 썼는가) 다. 피드 본문이 넉넉하면 그것을, 아니면 기사 쪽을 받아 더 긴 쪽을 쓴다."""
    url, feed_body, feed_thumbnail = entry['link'], entry['content'], entry['thumbnail_url']
    if len(feed_body) > RICH_FEED_CHARS and feed_thumbnail and '<img' in feed_body:
        return url, feed_body, feed_thumbnail, False
    page = pages(url)
    body, page_thumbnail = extract_article(page, url, source['selectors'], source['ads'])
    thumbnail = feed_thumbnail or page_thumbnail
    if text_length(body) < MIN_ARTICLE_CHARS:
        # 사이트 전용 영역이 비었으면 기본 후보로 같은 쪽을 다시 본다
        fallback, fallback_thumbnail = extract_article(page, url, None, source['ads'])
        if text_length(fallback) > text_length(body):
            body, thumbnail = fallback, thumbnail or fallback_thumbnail
    from_page = text_length(body) >= text_length(feed_body)
    return url, with_lead_image(body if from_page else feed_body, thumbnail, entry['title']), thumbnail, not from_page


def detailed_content(source, entry, pages):
    """언제나 기사 쪽을 받는다. 피드 본문이 더 길어도 추천 카드가 섞여 있어서 깨끗한 기사 쪽을 먼저 쓴다."""
    url = entry['link'].split('?')[0]
    body, page_thumbnail = extract_article(pages(url), url, source['selectors'], source['ads'])
    from_page = text_length(body) >= MIN_ARTICLE_CHARS
    return url, prune_outside_blocks(body if from_page else entry['content']), page_thumbnail or entry['thumbnail_url'], not from_page


CONTENT_RULES = {'best': best_content, 'detailed': detailed_content}


def item_of(source, entry, source_id, pages):
    """(저장할 글, 피드 요약만 담겼는가) 다."""
    url, body, thumbnail, is_feed_only = CONTENT_RULES[source['content']](source, entry, pages)
    item = {
        'source': source['name'], 'source_id': source_id, 'title': entry['title'], 'url': url,
        'author': entry['author'] or source['author'], 'published_at': entry['published'] or now_text(),
        'thumbnail_url': thumbnail, 'body': to_markdown(body), 'collected_at': now_text(),
    }
    return item, is_feed_only


def collect_source(source, limit, fetch, store):
    """수집원 하나의 수집 결과다. 이미 있는 글은 기사 쪽을 다시 받지 않는다."""
    entries = parse_feed(fetch(source['feed']), limit)
    if not entries:
        raise FetchError('upstream', '피드에서 글을 하나도 읽지 못했습니다.')
    pages = Pages(fetch)
    counts = {'new_count': 0, 'known_count': 0, 'feed_only_count': 0}
    for entry in entries:
        tail = entry_id(source, entry)
        if not tail or not entry['title'] or not entry['link']:
            continue
        source_id = source['prefix'] + tail
        if store.has_item(source['name'], source_id):
            counts['known_count'] += 1
            continue
        item, is_feed_only = item_of(source, entry, source_id, pages)
        is_new = store.add_item(item)
        counts['new_count' if is_new else 'known_count'] += 1
        counts['feed_only_count'] += is_new and is_feed_only
    return counts, pages.failures


def partial_note(feed_only_count, failures):
    """기사 쪽을 못 읽어 피드 요약만 담은 글이 있을 때 남기는 말이다."""
    reason = f' {failures[-1]}' if failures else ' 기사 쪽에서 본문 영역을 찾지 못했습니다.'
    return f'본문 대신 피드 요약만 담은 글이 {feed_only_count}개입니다.{reason}'


def run_source(source, limit, fetch, store):
    """수집원 하나를 돌리고 결과를 실행 기록에 남긴다. 실패해도 예외를 내지 않아서 다음 수집원이 이어서 돈다."""
    run = {'source': source['name'], 'started_at': now_text(), 'new_count': 0, 'known_count': 0, 'feed_only_count': 0}
    try:
        counts, failures = collect_source(source, limit, fetch, store)
        run.update(counts, status='ok')
        if counts['feed_only_count']:
            run.update(status='partial', code=failures[-1].code if failures else 'upstream', error=partial_note(counts['feed_only_count'], failures)[:ERROR_CHARS])
    except FetchError as error:
        run.update(status='error', code=error.code, error=str(error)[:ERROR_CHARS])
    except sqlite3.Error:
        raise
    except Exception as error:  # 사이트 하나의 뜻밖의 꼴이 전체 수집을 멈추지 않게 여기서 받아 기록한다
        run.update(status='error', code='upstream', error=f'글을 읽다가 실패했습니다. ({type(error).__name__})')
    run['finished_at'] = now_text()
    store.add_run(run)
    return run


def solver_url_of(environ, env_file=SOLVER_FILE):
    """막힌 쪽을 맡길 주소다. 없으면 빈 글이다."""
    if environ.get(SOLVER_ENV):
        return environ[SOLVER_ENV].strip()
    try:
        lines = Path(env_file).read_text(encoding='utf-8').splitlines()
    except OSError:
        return ''
    found = [line.split('=', 1)[1].strip() for line in lines if line.startswith(SOLVER_ENV + '=')]
    return found[-1] if found else ''


def collect(sources, limit, store, fetch=None):
    """수집원들을 차례로 돌린 실행 기록들이다."""
    fetcher = None if fetch else Fetcher(solver_url_of(os.environ))
    try:
        return [run_source(source, limit, fetch or fetcher, store) for source in sources]
    finally:
        if fetcher:
            fetcher.close()
