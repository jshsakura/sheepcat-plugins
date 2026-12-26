"""news-desk 플러그인의 수집, 본문 정리, 저장, MCP 서버를 시험한다. 망은 쓰지 않는다.

쓰는 법: news_mcp.py 머리에 적힌 판의 라이브러리로 돌린다.
  uv export -q --no-hashes --script plugins/news-desk/server/news_mcp.py -o /tmp/news-desk.txt
  uv run --no-project --with-requirements /tmp/news-desk.txt python -m unittest tests/test_news_desk.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'plugins' / 'news-desk' / 'server'))

import news_desk as tool  # noqa: E402
import news_mcp  # noqa: E402
from news_clean import clean_html  # noqa: E402
from news_collect import FetchError, Fetcher, solver_url_of  # noqa: E402
from news_extract import extract_article, parse_feed  # noqa: E402
from news_markdown import to_markdown  # noqa: E402
from news_sources import SOURCES, entry_id  # noqa: E402
from news_store import Store  # noqa: E402

SITE = 'https://news.example.com'
STORY = 'The studio confirmed the sequel during its showcase and said the team has doubled in size since the first game shipped. '
LONG_STORY = STORY * 3


def feed_xml(*slugs, body='<p>Short teaser.</p>'):
    entries = ''.join(
        f'<item><title>Story {slug}</title><link>{SITE}/{slug}?utm=feed</link><guid>{SITE}/{slug}</guid>'
        f'<pubDate>Sat, 26 Dec 2026 09:30:00 +0900</pubDate><dc:creator>Writer {slug}</dc:creator>'
        f'<description><![CDATA[{body}]]></description></item>'
        for slug in slugs
    )
    return f'<?xml version="1.0"?><rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/"><channel><title>Feed</title>{entries}</channel></rss>'


def page(body):
    return f'<html><head><meta property="og:image" content="{SITE}/cover.jpg"></head><body><nav>Menu</nav>{body}<footer>Footer</footer></body></html>'


PCGAMER_PAGE = page(
    '<article><div id="article-body">'
    f'<p>{LONG_STORY}</p><h2>What changed</h2><ul><li>New engine</li><li>Co-op mode</li></ul>'
    '<div class="hawk-widget"><a href="/deal">BUY NOW DEAL</a></div>'
    '<div class="slice-author-bio"><img src="/me.jpg"><p>BIO OF THE WRITER</p></div>'
    '<figure><img src="/shot.jpg" alt="Screenshot"><figcaption>CAPTION LINE HERE</figcaption></figure>'
    '<div class="newsletter-signup"><form><button>SIGN UP NOW</button></form></div>'
    '</div><div class="comments">COMMENT THREAD</div></article>'
)
KOTAKU_PAGE = page(
    '<article><div class="featured"><img src="/lead.jpg" alt="Lead"></div>'
    '<div class="byline">BY SOMEONE</div>'
    f'<div class="prose"><p>{LONG_STORY}</p><p>Second paragraph of the report.</p></div>'
    '<div class="post-bottom"><h3>Related posts</h3><a href="/a">OTHER STORY ONE</a><a href="/b">OTHER STORY TWO</a></div>'
    '<aside>SIDE NOTE</aside></article>'
)


class FakeWeb:
    """주소마다 정해 둔 글자를 주고, 부른 주소를 적어 둔다. 예외를 넣어 두면 그것을 낸다."""

    def __init__(self, pages):
        self.pages = pages
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        answer = self.pages.get(url, FetchError('upstream', '404'))
        if isinstance(answer, Exception):
            raise answer
        return answer


def web_for(name, article, slugs=('one', 'two')):
    """수집원 하나의 피드와 기사 쪽을 갖춘 가짜 망이다."""
    return FakeWeb({SOURCES[name]['feed']: feed_xml(*slugs), **{f'{SITE}/{slug}?utm=feed': article for slug in slugs}, **{f'{SITE}/{slug}': article for slug in slugs}})


class DeskCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.environ = {'NEWS_DESK_HOME': folder.name}
        self.store = Store(folder.name)

    def answer(self, command, params=None, fetch=None):
        return tool.answer_for(command, params or {}, self.environ, fetch=fetch or FakeWeb({}))

    def add_items(self, count, source='pcgamer', body='body'):
        for number in range(count):
            self.store.add_item({
                'source': source, 'source_id': f'{source}_{number}', 'title': f'Title {number:02d}', 'url': f'{SITE}/{number}', 'author': 'Writer',
                'published_at': f'2026-12-26T00:{number:02d}:00+00:00', 'thumbnail_url': None, 'body': body, 'collected_at': '2026-12-26T01:00:00+00:00',
            })


class CollectTest(DeskCase):
    def test_collecting_twice_adds_each_story_once_and_skips_known_article_pages(self):
        web = web_for('pcgamer', PCGAMER_PAGE)

        first = self.answer('collect', {'sources': ['pcgamer']}, web)
        asked_first = len(web.asked)
        second = self.answer('collect', {'sources': ['pcgamer']}, web)

        self.assertEqual((first['ok'], first['new'], first['known'], first['feed_only'], asked_first), (True, 2, 0, 0, 3))
        self.assertEqual(first['results'][0]['status'], 'ok')
        self.assertEqual((second['new'], second['known'], len(web.asked) - asked_first), (0, 2, 1))
        self.assertEqual(self.answer('items')['total'], 2)

    def test_a_failing_source_is_recorded_and_the_next_one_still_runs(self):
        web = web_for('pcgamer', PCGAMER_PAGE)
        web.pages[SOURCES['kotaku']['feed']] = FetchError('network', 'no route')

        out = self.answer('collect', {'sources': ['kotaku', 'pcgamer']}, web)
        rows = {row['source']: row for row in out['results']}

        self.assertEqual((out['ok'], out['failed'], out['new']), (True, 1, 2))
        self.assertEqual((rows['kotaku']['status'], rows['kotaku']['code'], rows['pcgamer']['new_count']), ('error', 'network', 2))
        self.assertEqual(len(self.answer('runs')['runs']), 2)

    def test_a_feed_without_entries_is_an_error_not_a_quiet_zero(self):
        out = self.answer('collect', {'sources': ['vg247']}, FakeWeb({SOURCES['vg247']['feed']: feed_xml()}))

        self.assertEqual((out['results'][0]['status'], out['results'][0]['code'], out['new']), ('error', 'upstream', 0))

    def test_an_article_page_that_fails_leaves_the_feed_text_as_the_body(self):
        web = FakeWeb({SOURCES['polygon']['feed']: feed_xml('one', body=f'<p>FEED ONLY TEXT. {STORY}</p>')})

        out = self.answer('collect', {'sources': ['polygon']}, web)
        body = self.answer('item', {'id': 1})['body']
        row = out['results'][0]

        self.assertEqual((out['new'], out['failed'], out['feed_only'], 'FEED ONLY TEXT' in body), (1, 0, 1, True))
        self.assertEqual((row['status'], row['feed_only_count'], row['code'], '404' in row['error']), ('partial', 1, 'upstream', True))

    def test_collect_without_names_runs_only_sources_that_are_on(self):
        for name in SOURCES:
            self.answer('source_set', {'name': name, 'enabled': name == 'pcgamer'})
        web = web_for('pcgamer', PCGAMER_PAGE)

        out = self.answer('collect', {'limit': 1}, web)
        self.answer('source_set', {'name': 'pcgamer', 'enabled': False})
        none_left = self.answer('collect', {}, web)

        self.assertEqual(([row['source'] for row in out['results']], out['new']), (['pcgamer'], 1))
        self.assertEqual((none_left['ok'], none_left['code']), (False, 'bad_input'))

    def test_collect_refuses_unknown_sources_and_limits_before_any_request(self):
        for params in ({'sources': ['nope']}, {'sources': []}, {'limit': 21}, {'limit': True}):
            web = FakeWeb({})

            out = self.answer('collect', params, web)

            self.assertEqual((out['ok'], out['code'], len(web.asked)), (False, 'bad_input', 0))

    def test_a_collected_story_keeps_its_link_author_time_and_cover(self):
        self.answer('collect', {'sources': ['kotaku'], 'limit': 1}, web_for('kotaku', KOTAKU_PAGE))

        item = self.answer('item', {'id': 1})

        self.assertEqual((item['url'], item['author'], item['published_at']), (f'{SITE}/one?utm=feed', 'Writer one', '2026-12-26T00:30:00+00:00'))
        self.assertEqual((item['thumbnail_url'], item['state']), (f'{SITE}/cover.jpg', 'new'))


class CleaningTest(unittest.TestCase):
    def body_of(self, name, article):
        source = SOURCES[name]
        content, _ = extract_article(article, f'{SITE}/one', source['selectors'], source['ads'])
        return to_markdown(content)

    def test_pcgamer_rules_keep_the_article_and_drop_widgets_bios_and_captions(self):
        body = self.body_of('pcgamer', PCGAMER_PAGE)

        self.assertEqual((STORY.strip() in body, '## What changed' in body, '- Co-op mode' in body, f'![Screenshot]({SITE}/shot.jpg)' in body), (True, True, True, True))
        for noise in ('BUY NOW DEAL', 'BIO OF THE WRITER', 'CAPTION LINE HERE', 'SIGN UP NOW', 'COMMENT THREAD', 'Menu'):
            self.assertNotIn(noise, body)

    def test_kotaku_rules_keep_the_lead_image_and_drop_bylines_and_related_posts(self):
        body = self.body_of('kotaku', KOTAKU_PAGE)

        self.assertEqual((f'![Lead]({SITE}/lead.jpg)' in body, 'Second paragraph of the report.' in body), (True, True))
        for noise in ('BY SOMEONE', 'OTHER STORY ONE', 'Related posts', 'SIDE NOTE', 'Footer'):
            self.assertNotIn(noise, body)

    def test_gamespot_takes_the_article_page_and_prunes_recommendation_cards(self):
        article = page(f'<div class="content-entity-body"><p>{LONG_STORY}</p><div class="shelf-card"><p>LATEST STORY CARD</p></div></div>')
        web = web_for('gamespot', article, slugs=('one',))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        out = tool.answer_for('collect', {'sources': ['gamespot']}, {'NEWS_DESK_HOME': folder.name}, fetch=web)
        item = tool.answer_for('item', {'id': 1}, {'NEWS_DESK_HOME': folder.name})

        self.assertEqual((out['new'], item['url'], 'LATEST STORY CARD' in item['body'], STORY.strip() in item['body']), (1, f'{SITE}/one', False, True))

    def test_a_block_that_holds_most_of_the_article_survives_an_ad_like_class_name(self):
        article = page(f'<article><div class="flw-sponsored-disclaimer"><p>{STORY * 20}</p></div><div class="promo-box">PROMO TEXT</div></article>')

        content, _ = extract_article(article, f'{SITE}/one', ('article',), ())

        self.assertEqual((STORY.strip() in content, 'PROMO TEXT' in content), (True, False))

    def test_a_lead_image_that_repeats_the_cover_is_dropped_from_the_body(self):
        article = page(f'<article><figure><img src="/cover.jpg?w=1200"></figure><p>{LONG_STORY}</p></article>')

        content, thumbnail = extract_article(article, f'{SITE}/one', ('article',), ())

        self.assertEqual((thumbnail, 'cover.jpg' in content, STORY.strip() in content), (f'{SITE}/cover.jpg', False, True))

    def test_video_frames_become_links_and_other_frames_and_trackers_go_away(self):
        cleaned = clean_html(
            '<p>Watch the trailer.</p><div><iframe src="https://www.youtube.com/embed/AAAAAAAAAAA" title="Trailer"></iframe></div>'
            '<iframe src="https://ads.example.com/frame"></iframe><img src="https://t.example.com/pixel.gif">'
            '<img data-src="/lazy.jpg" src="data:image/gif;base64,AAAA" class="lazy" loading="lazy">', SITE)

        self.assertEqual(('<iframe' in cleaned, 'https://www.youtube.com/watch?v=AAAAAAAAAAA' in cleaned, 'pixel.gif' in cleaned), (False, True, False))
        self.assertEqual((f'src="{SITE}/lazy.jpg"' in cleaned, 'loading' in cleaned), (True, False))

    def test_cleaning_drops_author_boxes_share_links_and_link_piles_but_keeps_tweets_and_photos(self):
        cleaned = clean_html(
            f'<p>{STORY}</p><div class="author-card"><img src="/me.jpg">ABOUT THE AUTHOR</div>'
            '<a href="https://www.facebook.com/sharer?u=x">POST THIS</a>'
            '<div><h3>You may also like</h3><a href="/a">LINK ONE</a><a href="/b">LINK TWO</a></div>'
            '<ul><li><a href="/1">PILE A</a></li><li><a href="/2">PILE B</a></li><li><a href="/3">PILE C</a></li><li><a href="/4">PILE D</a></li></ul>'
            '<p>See <a href="https://x.com/studio/status/123">the post</a>.</p><div class="gallery"><img src="/g1.jpg"></div>', SITE)

        for noise in ('ABOUT THE AUTHOR', 'POST THIS', 'LINK ONE', 'PILE A'):
            self.assertNotIn(noise, cleaned)
        self.assertEqual(('status/123' in cleaned, f'{SITE}/g1.jpg' in cleaned, STORY.strip() in cleaned), (True, True, True))

    def test_feed_entries_carry_a_utc_time_and_cleaned_content(self):
        entries = parse_feed(feed_xml('one', 'two', 'three', body='<p>Teaser.</p><script>track()</script>'), 2)

        self.assertEqual((len(entries), entries[0]['published'], entries[0]['content']), (2, '2026-12-26T00:30:00+00:00', '<p>Teaser.</p>'))

    def test_entry_ids_follow_each_site_rule(self):
        cases = (
            ('pcgamer', {'guid': 'https://x.example.com/news/some-story/'}, 'some-story'),
            ('kotaku', {'guid': 'https://x.example.com/?p=2000123'}, '2000123'),
            ('pushsquare', {'guid': 'https://x.example.com/#article-199542'}, '199542'),
            ('gamespot', {'guid': 'ignored', 'link': 'https://x.example.com/articles/a-story/1100-1/?ftag=feed'}, '1100-1'),
            ('vg247', {}, ''),
        )
        for name, entry, expected in cases:
            self.assertEqual(entry_id(SOURCES[name], entry), expected, name)


class MarkdownTest(unittest.TestCase):
    def test_headings_lists_links_images_and_emphasis_become_markdown(self):
        text = to_markdown(
            '<h2>Price and date</h2><p>It costs <strong>$40</strong> and is <em>out now</em>, says <a href="https://store.example.com/g">the store</a>.</p>'
            '<ul><li>PC</li><li>Console<ul><li>Next gen</li></ul></li></ul><ol><li>First</li><li>Second</li></ol>'
            '<figure><img src="https://img.example.com/a.jpg" alt="Key art"><figcaption>The hero</figcaption></figure>')

        self.assertEqual(text.split('\n\n'), [
            '## Price and date',
            'It costs **$40** and is *out now*, says [the store](https://store.example.com/g).',
            '- PC\n- Console\n  - Next gen',
            '1. First\n2. Second',
            '![Key art](https://img.example.com/a.jpg)',
            '*The hero*',
        ])

    def test_quotes_tables_and_line_breaks_keep_their_shape(self):
        text = to_markdown(
            '<blockquote><p>We are not done.</p><p>Not yet.</p></blockquote>'
            '<table><tr><th>Edition</th><th>Price</th></tr><tr><td>Standard</td><td>$40</td></tr></table>'
            '<div>Line one<br>Line two</div><h1>Top</h1><p> </p><pre>code line</pre>')

        self.assertEqual(text.split('\n\n'), [
            '> We are not done.\n>\n> Not yet.',
            '| Edition | Price |\n| --- | --- |\n| Standard | $40 |',
            'Line one\nLine two',
            '## Top',
            '```\ncode line\n```',
        ])

    def test_dead_links_and_image_links_do_not_leave_link_syntax(self):
        text = to_markdown('<p><a href="#top">Back</a> <a href="https://x.example.com/big.jpg"><img src="https://x.example.com/s.jpg" alt=""></a></p>')

        self.assertEqual(text, 'Back ![](https://x.example.com/s.jpg)')


class ItemsTest(DeskCase):
    def test_lists_page_by_twenty_newest_first_and_leave_bodies_out(self):
        self.add_items(25)

        first, second = self.answer('items'), self.answer('items', {'page': 2})

        self.assertEqual((len(first['items']), len(second['items']), first['total'], first['total_pages']), (20, 5, 25, 2))
        self.assertEqual((first['items'][0]['title'], second['items'][-1]['title'], 'body' in first['items'][0], first['items'][0]['body_chars']), ('Title 24', 'Title 00', False, 4))

    def test_lists_filter_by_state_source_and_title(self):
        self.add_items(3)
        self.add_items(2, source='kotaku')
        self.answer('mark', {'id': 1, 'state': 'skipped'})

        counts = [self.answer('items', params)['total'] for params in ({'state': 'new'}, {'source': 'kotaku'}, {'search': 'title 02'}, {'state': 'posted'})]

        self.assertEqual(counts, [4, 2, 1, 0])

    def test_one_item_clips_a_long_body_and_reads_on_from_an_offset(self):
        self.add_items(1, body='가' * 25_000)

        head = self.answer('item', {'id': 1})
        rest = self.answer('item', {'id': 1, 'offset': 20_000})

        self.assertEqual((len(head['body']), head['body_chars'], head['body_clipped']), (20_000, 25_000, True))
        self.assertEqual((len(rest['body']), rest['body_clipped']), (5_000, False))

    def test_marking_posted_records_the_ghost_post_and_shows_in_the_source_counts(self):
        self.add_items(2)

        out = self.answer('mark', {'id': 2, 'state': 'posted', 'note': '번역해 올림', 'ghost_id': 'abc123', 'ghost_url': 'https://blog.example.com/p/abc123/'})
        row = next(row for row in self.answer('sources')['sources'] if row['name'] == 'pcgamer')

        self.assertEqual((out['ok'], out['state'], out['ghost_id'], out['ghost_url']), (True, 'posted', 'abc123', 'https://blog.example.com/p/abc123/'))
        self.assertEqual((row['items'], row['new_items'], row['enabled'], row['last_run']), (2, 1, True, None))

    def test_marking_refuses_bad_states_urls_and_missing_items(self):
        self.add_items(1)
        cases = (
            ({'id': 1, 'state': 'deleted'}, 'bad_input'), ({'id': 1}, 'bad_input'), ({'id': '1', 'state': 'picked'}, 'bad_input'),
            ({'id': 1, 'state': 'posted', 'ghost_url': 'javascript:alert(1)'}, 'bad_input'), ({'id': 9, 'state': 'picked'}, 'not_found'),
        )
        for params, code in cases:
            out = self.answer('mark', params)

            self.assertEqual((out['ok'], out['code']), (False, code), params)
        self.assertEqual(self.answer('item', {'id': 1})['state'], 'new')

    def test_sources_show_the_last_run_of_each_source(self):
        self.answer('collect', {'sources': ['pcgamer'], 'limit': 1}, web_for('pcgamer', PCGAMER_PAGE))

        rows = {row['name']: row for row in self.answer('sources')['sources']}

        self.assertEqual(len(rows), len(SOURCES))
        self.assertEqual((rows['pcgamer']['last_status'], rows['pcgamer']['last_new'], rows['kotaku']['last_status']), ('ok', 1, None))

    def test_a_store_that_cannot_be_opened_answers_storage(self):
        with tempfile.NamedTemporaryFile() as blocker:
            out = tool.answer_for('items', {}, {'NEWS_DESK_HOME': blocker.name + '/inside'})

        self.assertEqual((out['ok'], out['code']), (False, 'storage'))


class NewsMcpTest(DeskCase):
    def test_every_tool_has_a_command_and_every_command_has_a_tool(self):
        commands = sorted(command for command, _ in news_mcp.TOOLS.values())

        self.assertEqual(commands, sorted(tool.COMMANDS))

    def test_tools_list_names_start_with_news_and_declare_closed_schemas(self):
        listed = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, self.environ)['result']['tools']

        self.assertEqual(len(listed), len(tool.COMMANDS))
        self.assertTrue(all(item['name'].startswith('news_') and item['inputSchema']['additionalProperties'] is False for item in listed))
        self.assertTrue(all(set(item['inputSchema']['required']) <= set(item['inputSchema']['properties']) for item in listed))

    def test_a_tool_call_returns_the_answer_as_json_text_and_flags_refusals(self):
        self.add_items(1)
        good = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'news_items', 'arguments': {}}}
        bad = {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'news_item', 'arguments': {'id': 'x'}}}

        listed, refused = (news_mcp.reply_to(message, self.environ)['result'] for message in (good, bad))

        self.assertEqual((listed['isError'], json.loads(listed['content'][0]['text'])['total']), (False, 1))
        self.assertEqual((refused['isError'], json.loads(refused['content'][0]['text'])['code']), (True, 'bad_input'))

    def test_unknown_tools_and_methods_are_rpc_errors_and_notifications_get_no_reply(self):
        unknown = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'nope'}}, self.environ)
        method = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 4, 'method': 'nope'}, self.environ)

        self.assertEqual((unknown['error']['code'], method['error']['code']), (news_mcp.INVALID_PARAMS, news_mcp.METHOD_NOT_FOUND))
        self.assertIsNone(news_mcp.reply_to({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, self.environ))

    def test_the_server_version_matches_the_plugin_manifest(self):
        manifest = json.loads((Path(news_mcp.__file__).resolve().parent.parent / '.claude-plugin' / 'plugin.json').read_text(encoding='utf-8'))

        self.assertEqual(news_mcp.SERVER['version'], manifest['version'])


class SolverFallbackTest(unittest.TestCase):
    """막힌 쪽만 FlareSolverr 로 넘어간다."""

    def fetcher(self, page_status, solver_reply, solver_url='http://solver.example.com:8191'):
        import httpx
        self.asked = []

        def handle(request):
            self.asked.append((request.method, request.url.host))
            if request.url.host == 'solver.example.com':
                if isinstance(solver_reply, Exception):
                    raise solver_reply
                return httpx.Response(200, json=solver_reply)
            return httpx.Response(page_status, text='direct page')

        fetcher = Fetcher(solver_url, transport=httpx.MockTransport(handle))
        fetcher.wait_for = lambda host: None
        self.addCleanup(fetcher.close)
        return fetcher

    def test_a_blocked_page_comes_back_through_the_solver(self):
        fetch = self.fetcher(403, {'status': 'ok', 'solution': {'status': 200, 'response': '<html>solved</html>'}})

        self.assertEqual(fetch(f'{SITE}/a'), '<html>solved</html>')
        self.assertEqual(self.asked, [('GET', 'news.example.com'), ('POST', 'solver.example.com')])

    def test_a_page_that_answers_is_never_sent_to_the_solver(self):
        fetch = self.fetcher(200, {'solution': {'status': 200, 'response': 'unused'}})

        self.assertEqual((fetch(f'{SITE}/a'), len(self.asked)), ('direct page', 1))

    def test_a_missing_page_is_not_sent_to_the_solver(self):
        fetch = self.fetcher(404, {'solution': {'status': 200, 'response': 'unused'}})

        with self.assertRaises(FetchError):
            fetch(f'{SITE}/a')
        self.assertEqual(len(self.asked), 1)

    def test_a_solver_that_also_fails_keeps_the_site_refusal(self):
        fetch = self.fetcher(403, {'status': 'error', 'solution': {'status': 403, 'response': 'blocked'}})

        with self.assertRaises(FetchError) as caught:
            fetch(f'{SITE}/a')
        self.assertIn('403', str(caught.exception))

    def test_an_unreachable_solver_is_asked_once_per_collection(self):
        import httpx
        fetch = self.fetcher(403, httpx.ConnectError('down'))

        for _ in range(2):
            with self.assertRaises(FetchError):
                fetch(f'{SITE}/a')
        self.assertEqual([method for method, _ in self.asked], ['GET', 'POST', 'GET'])

    def test_the_solver_address_comes_from_the_environment_then_the_settings_file(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        saved = Path(folder.name) / 'scrape.env'
        saved.write_text('FLARESOLVERR_URL=http://saved.example.com:8191\n', encoding='utf-8')
        missing = Path(folder.name) / 'none.env'

        self.assertEqual(solver_url_of({'FLARESOLVERR_URL': 'http://env.example.com:8191'}, saved), 'http://env.example.com:8191')
        self.assertEqual(solver_url_of({}, saved), 'http://saved.example.com:8191')
        self.assertEqual(solver_url_of({}, missing), '')

    def test_an_empty_solver_address_turns_the_fallback_off(self):
        fetch = self.fetcher(403, {'solution': {'status': 200, 'response': 'unused'}}, solver_url='')

        with self.assertRaises(FetchError):
            fetch(f'{SITE}/a')
        self.assertEqual(len(self.asked), 1)


if __name__ == '__main__':
    unittest.main()
