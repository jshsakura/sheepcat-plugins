"""모은 글을 두는 SQLite 저장소다. 글, 수집원 설정, 실행 기록 세 표를 둔다. 파이썬 기본 라이브러리만 쓴다."""
import sqlite3
from contextlib import closing
from pathlib import Path

HOME_ENV = 'NEWS_DESK_HOME'
DEFAULT_HOME = Path.home() / '.sheepcat' / 'news'
DB_NAME = 'news.db'
STATES = ('new', 'picked', 'skipped', 'posted')
BUSY_SECONDS = 15
SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    author TEXT,
    published_at TEXT NOT NULL,
    thumbnail_url TEXT,
    body TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'new',
    note TEXT,
    ghost_id TEXT,
    ghost_url TEXT,
    collected_at TEXT NOT NULL,
    marked_at TEXT,
    UNIQUE (source, source_id)
);
CREATE INDEX IF NOT EXISTS items_by_state ON items (state, published_at);
CREATE TABLE IF NOT EXISTS source_settings (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,
    new_count INTEGER NOT NULL DEFAULT 0,
    known_count INTEGER NOT NULL DEFAULT 0,
    feed_only_count INTEGER NOT NULL DEFAULT 0,
    code TEXT,
    error TEXT
);
"""
ITEM_COLUMNS = ('source', 'source_id', 'title', 'url', 'author', 'published_at', 'thumbnail_url', 'body', 'collected_at')
LIST_COLUMNS = 'id, source, title, url, author, published_at, state, collected_at, ghost_url, length(body) AS body_chars'
MARK_COLUMNS = ('state', 'note', 'ghost_id', 'ghost_url', 'marked_at')
RUN_COLUMNS = ('source', 'started_at', 'finished_at', 'status', 'new_count', 'known_count', 'feed_only_count', 'code', 'error')


def home_of(environ):
    return Path(environ.get(HOME_ENV) or DEFAULT_HOME)


class Store:
    """저장소 하나다. 부를 때마다 연결을 열고 닫아서 서버 여럿이 같은 파일을 써도 된다."""

    def __init__(self, home):
        self.path = Path(home) / DB_NAME
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.write(lambda db: db.executescript(SCHEMA))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=BUSY_SECONDS)
        db.row_factory = sqlite3.Row
        return db

    def read(self, sql, values=()):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(sql, values)]

    def write(self, work):
        with closing(self.connect()) as db, db:
            return work(db)

    def has_item(self, source, source_id):
        return bool(self.read('SELECT 1 FROM items WHERE source = ? AND source_id = ?', (source, source_id)))

    def add_item(self, item):
        """글 하나를 넣는다. 이미 있으면 그대로 두고 False 를 준다."""
        marks = ', '.join('?' for _ in ITEM_COLUMNS)
        sql = f"INSERT OR IGNORE INTO items ({', '.join(ITEM_COLUMNS)}) VALUES ({marks})"
        return self.write(lambda db: db.execute(sql, [item[name] for name in ITEM_COLUMNS]).rowcount) == 1

    def item(self, item_id):
        rows = self.read('SELECT * FROM items WHERE id = ?', (item_id,))
        return rows[0] if rows else None

    def items(self, filters, limit, offset):
        """(이 쪽의 글, 조건에 맞는 전체 수) 다. 본문은 싣지 않는다."""
        clauses = {'state': 'state = ?', 'source': 'source = ?', 'search': "title LIKE '%' || ? || '%'"}
        used = [name for name in clauses if filters.get(name)]
        where = ('WHERE ' + ' AND '.join(clauses[name] for name in used)) if used else ''
        values = [filters[name] for name in used]
        total = self.read(f'SELECT count(*) AS total FROM items {where}', values)[0]['total']
        rows = self.read(f'SELECT {LIST_COLUMNS} FROM items {where} ORDER BY published_at DESC, id DESC LIMIT ? OFFSET ?', (*values, limit, offset))
        return rows, total

    def mark(self, item_id, changes):
        """글의 상태와 메모, 고스트 글 정보를 바꾼다. 바뀐 줄 수를 준다."""
        names = [name for name in MARK_COLUMNS if name in changes]
        sql = f"UPDATE items SET {', '.join(f'{name} = ?' for name in names)} WHERE id = ?"
        return self.write(lambda db: db.execute(sql, [*(changes[name] for name in names), item_id]).rowcount)

    def enabled_map(self):
        return {row['name']: bool(row['enabled']) for row in self.read('SELECT name, enabled FROM source_settings')}

    def set_enabled(self, name, enabled):
        sql = 'INSERT INTO source_settings (name, enabled) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET enabled = excluded.enabled'
        self.write(lambda db: db.execute(sql, (name, int(enabled))))

    def add_run(self, run):
        marks = ', '.join('?' for _ in RUN_COLUMNS)
        sql = f"INSERT INTO runs ({', '.join(RUN_COLUMNS)}) VALUES ({marks})"
        self.write(lambda db: db.execute(sql, [run.get(name) for name in RUN_COLUMNS]))

    def runs(self, source, limit):
        where = 'WHERE source = ?' if source else ''
        return self.read(f'SELECT * FROM runs {where} ORDER BY id DESC LIMIT ?', (*([source] if source else []), limit))

    def last_runs(self):
        """수집원마다 마지막 실행 한 줄이다."""
        rows = self.read('SELECT * FROM runs WHERE id IN (SELECT max(id) FROM runs GROUP BY source)')
        return {row['source']: row for row in rows}

    def counts(self):
        """수집원마다 상태별 글 수다."""
        found = {}
        for row in self.read('SELECT source, state, count(*) AS total FROM items GROUP BY source, state'):
            found.setdefault(row['source'], {})[row['state']] = row['total']
        return found
