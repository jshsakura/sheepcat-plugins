"""고스트 블로그에 글을 올리는 동작들이다. 초안 만들기, 내 초안 고치기, 발행, 예약, 내 초안 보기를 한다.

이 도구가 만든 글에는 내부 태그 #sheepcat 이 붙는다. 고치기, 발행, 예약은 그 태그가 있는 글에만 한다.
사람이 쓴 글은 건드리지 않게 하려는 장치다. 지우는 명령은 두지 않는다.
주소와 Admin API 키는 환경(GHOST_URL, GHOST_ADMIN_API_KEY)에서 읽고 없으면 ~/.sheepcat/ghost.env 에서 읽는다.
본문은 마크다운 글이고 고스트의 마크다운 카드 하나로 싣는다. MCP 서버(ghost_mcp.py)가 이 파일의 operate 를 부른다.
"""
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

POSTS_PATH = '/ghost/api/admin/posts/'
API_VERSION = 'v5.0'
TOKEN_SECONDS = 300
TIMEOUT_SECONDS = 20
ENV_FILE = Path.home() / '.sheepcat' / 'ghost.env'
ENV_NAMES = ('GHOST_URL', 'GHOST_ADMIN_API_KEY')
OWN_TAG = '#sheepcat'
OWN_TAG_SLUG = 'hash-sheepcat'
MAX_TITLE_CHARS = 255
MAX_BODY_CHARS = 200_000
MAX_EXCERPT_CHARS = 300
MAX_TAGS = 8
MINE_ROWS = 30
URL_SCHEMES = ('https://', 'http://')
OPEN_STATES = ('draft', 'scheduled')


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
    """(주소, 키 아이디, 비밀 바이트) 다. 없거나 모양이 틀리면 Refusal 이다."""
    saved = read_env_file(env_file)
    base_url, key = ((environ.get(name) or saved.get(name) or '').strip() for name in ENV_NAMES)
    key_id, separator, secret = key.partition(':')
    try:
        secret_bytes = bytes.fromhex(secret)
    except ValueError:
        secret_bytes = b''
    if not base_url.startswith(URL_SCHEMES) or not key_id or not separator or not secret_bytes:
        raise Refusal('unconfigured', '고스트 주소와 Admin API 키가 설정되지 않았거나 모양이 틀렸습니다.')
    return base_url.rstrip('/'), key_id, secret_bytes


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def admin_token(key_id, secret, now):
    issued = int(now)
    parts = (
        {'alg': 'HS256', 'typ': 'JWT', 'kid': key_id},
        {'iat': issued, 'exp': issued + TOKEN_SECONDS, 'aud': '/admin/'},
    )
    signed = '.'.join(b64url(json.dumps(part, separators=(',', ':')).encode('utf-8')) for part in parts)
    return f"{signed}.{b64url(hmac.new(secret, signed.encode('ascii'), hashlib.sha256).digest())}"


def http_send(method, url, headers, body):
    """(상태, JSON 본문) 이다. 본문이 JSON 이 아니면 본문은 None 이다."""
    data = json.dumps(body).encode('utf-8') if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, None


class Ghost:
    """글 목록 API 한 곳만 부른다. send 는 시험에서 바꿔 끼운다."""

    def __init__(self, settings, send=http_send, now=time.time):
        self.base_url, self.key_id, self.secret = settings
        self.send, self.now = send, now

    def call(self, method, path, body=None):
        headers = {
            'Authorization': f'Ghost {admin_token(self.key_id, self.secret, self.now())}',
            'Accept-Version': API_VERSION, 'Accept': 'application/json', 'Content-Type': 'application/json',
        }
        try:
            status, answer = self.send(method, self.base_url + POSTS_PATH + path, headers, body)
        except Exception as error:  # 예외 글에는 주소나 표가 섞일 수 있어 이름만 싣는다.
            raise Refusal('network', f'고스트에 닿지 못했습니다. ({type(error).__name__})') from None
        if status in (401, 403):
            raise Refusal('denied', '고스트가 키를 받지 않았습니다. Admin API 키를 확인해 주세요.')
        if status == 404:
            raise Refusal('not_found', '그 번호의 글이 없습니다.')
        posts = answer.get('posts') if isinstance(answer, dict) else None
        if status not in (200, 201) or not isinstance(posts, list):
            raise Refusal('upstream', f'고스트가 {status} 를 돌려주었습니다.')
        return posts

    def own_post(self, post_id):
        """이 도구가 만든 글이다. 태그가 없으면 Refusal 이다."""
        if not post_id.isalnum():
            raise Refusal('bad_input', '글 번호의 모양이 틀렸습니다.')
        posts = self.call('GET', f'{post_id}/?include=tags')
        post = posts[0] if posts and isinstance(posts[0], dict) else {}
        tags = post.get('tags') if isinstance(post.get('tags'), list) else []
        if not any(isinstance(tag, dict) and tag.get('slug') == OWN_TAG_SLUG for tag in tags):
            raise Refusal('not_mine', '이 도구가 만든 글이 아니어서 건드리지 않습니다.')
        return post

    def change(self, post, fields, allowed_states):
        if post.get('status') not in allowed_states:
            raise Refusal('bad_state', f"지금 상태({post.get('status')})에서는 할 수 없습니다.")
        changed = self.call('PUT', f"{post['id']}/", {'posts': [{**fields, 'updated_at': post.get('updated_at')}]})
        return changed[0] if changed else {}


def lexical_of(markdown):
    card = {'type': 'markdown', 'version': 1, 'markdown': markdown}
    root = {'children': [card], 'direction': None, 'format': '', 'indent': 0, 'type': 'root', 'version': 1}
    return json.dumps({'root': root}, ensure_ascii=False)


def body_of(raw):
    text = str(raw or '').strip()
    if not text or len(text) > MAX_BODY_CHARS:
        raise Refusal('bad_input', f'본문은 비어 있지 않고 {MAX_BODY_CHARS}자 이하여야 합니다.')
    return text


def title_of(raw):
    title = ' '.join(str(raw or '').split())
    if not title or len(title) > MAX_TITLE_CHARS:
        raise Refusal('bad_input', f'제목은 비어 있지 않고 {MAX_TITLE_CHARS}자 이하여야 합니다.')
    return title


def tags_of(raw):
    names = [name.strip() for name in str(raw or '').split(',') if name.strip() and not name.strip().startswith('#')]
    if len(names) > MAX_TAGS:
        raise Refusal('bad_input', f'태그는 {MAX_TAGS}개까지입니다.')
    return [{'name': name} for name in names] + [{'name': OWN_TAG}]


def utc_of(raw, now):
    """시간대가 붙은 앞날의 시각을 고스트가 받는 UTC 글로 바꾼다."""
    try:
        moment = datetime.fromisoformat(str(raw))
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise Refusal('bad_input', '--at 은 2026-12-27T09:00:00+09:00 처럼 시간대가 붙은 시각이어야 합니다.')
    if moment.timestamp() <= now:
        raise Refusal('bad_input', '예약 시각은 지금보다 뒤여야 합니다.')
    return moment.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def summary_of(post):
    return {name: post.get(name) or '' for name in ('id', 'title', 'status', 'url', 'published_at')}


def operate(command, params, ghost):
    """명령 하나를 하고 답에 실을 칸을 돌려준다. 못 하면 Refusal 이다."""
    if command == 'draft':
        fields = {'title': title_of(params.get('title')), 'lexical': lexical_of(body_of(params.get('body'))), 'status': 'draft', 'tags': tags_of(params.get('tags'))}
        excerpt = ' '.join(str(params.get('excerpt') or '').split())[:MAX_EXCERPT_CHARS]
        created = ghost.call('POST', '', {'posts': [{**fields, **({'custom_excerpt': excerpt} if excerpt else {})}]})
        return summary_of(created[0] if created else {})
    if command == 'mine':
        posts = ghost.call('GET', f'?filter=tag:{OWN_TAG_SLUG}%2Bstatus:draft&order=updated_at%20desc&limit={MINE_ROWS}&fields=id,title,status,url,published_at')
        return {'posts': [summary_of(post) for post in posts if isinstance(post, dict)]}
    post = ghost.own_post(str(params.get('id') or ''))
    if command == 'revise':
        fields = {'lexical': lexical_of(body_of(params.get('body'))), **({'title': title_of(params['title'])} if params.get('title') else {})}
        return summary_of(ghost.change(post, fields, OPEN_STATES))
    if command == 'publish':
        return summary_of(ghost.change(post, {'status': 'published'}, OPEN_STATES))
    if command == 'schedule':
        return summary_of(ghost.change(post, {'status': 'scheduled', 'published_at': utc_of(params.get('at'), ghost.now())}, ('draft',)))
    raise Refusal('bad_input', f'모르는 명령입니다: {command}')


def answer_for(command, params, environ, send=http_send, now=time.time, env_file=ENV_FILE):
    try:
        return {'ok': True, **operate(command, params, Ghost(settings_of(environ, env_file), send, now))}
    except Refusal as refusal:
        return {'ok': False, 'code': refusal.code, 'error': str(refusal)}
