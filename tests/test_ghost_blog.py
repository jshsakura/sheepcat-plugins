"""ghost-blog 플러그인의 동작과 MCP 서버를 시험한다. 쓰는 법: python3 -m unittest tests/test_ghost_blog.py"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'plugins' / 'ghost-blog' / 'server'))

import ghost_mcp  # noqa: E402
import ghost_post as tool  # noqa: E402

KEY_SECRET = 'ab' * 32
ENV = {'GHOST_URL': 'https://blog.example.com/', 'GHOST_ADMIN_API_KEY': f"{'a' * 24}:{KEY_SECRET}"}
NOW = 1_800_000_000
NO_FILE = Path('/nonexistent/ghost.env')
OWN = [{'name': '#sheepcat', 'slug': 'hash-sheepcat'}]


def post(**changes):
    base = {'id': 'abc123', 'title': '글', 'status': 'draft', 'url': 'https://blog.example.com/p/x/', 'updated_at': '2026-12-26T01:00:00.000Z', 'tags': OWN}
    return {**base, **changes}


class FakeGhost:
    """요청을 적어 두고 정해 둔 답을 차례로 준다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append({'method': method, 'url': url, 'headers': headers, 'body': body})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def ok(*posts, status=200):
    return status, {'posts': list(posts)}


BODY = '## 소제목\n\n첫 문단입니다.\n'
AT = '2027-06-01T09:00:00+09:00'


class GhostPostTest(unittest.TestCase):
    def answer(self, command, params, send, environ=ENV):
        return tool.answer_for(command, params, environ, send=send, now=lambda: NOW, env_file=NO_FILE)

    def test_draft_creates_a_draft_with_the_own_tag_and_keeps_line_breaks(self):
        send = FakeGhost(ok(post(), status=201))

        out = self.answer('draft', {'title': ' 새  글 ', 'body': BODY, 'tags': '게임, 리뷰, #내부'}, send)

        sent = send.calls[0]['body']['posts'][0]
        card = json.loads(sent['lexical'])['root']['children'][0]
        self.assertEqual((out['ok'], out['id'], out['status']), (True, 'abc123', 'draft'))
        self.assertEqual((send.calls[0]['method'], send.calls[0]['url']), ('POST', 'https://blog.example.com/ghost/api/admin/posts/'))
        self.assertEqual((sent['title'], sent['status']), ('새 글', 'draft'))
        self.assertEqual([tag['name'] for tag in sent['tags']], ['게임', '리뷰', '#sheepcat'])
        self.assertEqual((card['type'], card['markdown']), ('markdown', '## 소제목\n\n첫 문단입니다.'))
        self.assertTrue(send.calls[0]['headers']['Authorization'].startswith('Ghost '))

    def test_publish_reads_the_post_first_and_sends_only_the_status_change(self):
        send = FakeGhost(ok(post()), ok(post(status='published')))

        out = self.answer('publish', {'id': 'abc123'}, send)

        self.assertEqual((out['ok'], out['status']), (True, 'published'))
        self.assertEqual([call['method'] for call in send.calls], ['GET', 'PUT'])
        self.assertEqual(send.calls[1]['body'], {'posts': [{'status': 'published', 'updated_at': '2026-12-26T01:00:00.000Z'}]})

    def test_posts_without_the_own_tag_are_never_written(self):
        for command, params in (('publish', {}), ('schedule', {'at': AT}), ('revise', {'body': BODY})):
            send = FakeGhost(ok(post(tags=[{'name': '게임', 'slug': 'game'}])))

            out = self.answer(command, {'id': 'abc123', **params}, send)

            self.assertEqual((out['ok'], out['code'], command), (False, 'not_mine', command))
            self.assertEqual([call['method'] for call in send.calls], ['GET'])

    def test_published_posts_are_not_revised_and_scheduled_posts_are_not_rescheduled(self):
        revise = self.answer('revise', {'id': 'abc123', 'body': BODY}, FakeGhost(ok(post(status='published'))))
        schedule = self.answer('schedule', {'id': 'abc123', 'at': AT}, FakeGhost(ok(post(status='scheduled'))))

        self.assertEqual((revise['code'], schedule['code']), ('bad_state', 'bad_state'))

    def test_schedule_sends_the_time_in_utc_and_refuses_past_or_naive_times(self):
        send = FakeGhost(ok(post()), ok(post(status='scheduled')))

        out = self.answer('schedule', {'id': 'abc123', 'at': AT}, send)
        past = self.answer('schedule', {'id': 'abc123', 'at': '2020-01-01T09:00:00+09:00'}, FakeGhost(ok(post())))
        naive = self.answer('schedule', {'id': 'abc123', 'at': '2027-06-01T09:00:00'}, FakeGhost(ok(post())))

        self.assertTrue(out['ok'])
        self.assertEqual(send.calls[1]['body']['posts'][0]['published_at'], '2027-06-01T00:00:00.000Z')
        self.assertEqual((past['code'], naive['code']), ('bad_input', 'bad_input'))

    def test_bad_inputs_are_refused_before_any_request(self):
        send = FakeGhost()

        outs = [
            self.answer('draft', {'title': '  ', 'body': BODY}, send),
            self.answer('draft', {'title': '글', 'body': '  \n'}, send),
            self.answer('draft', {'title': '글'}, send),
            self.answer('publish', {'id': '../admin'}, send),
            self.answer('publish', {}, send),
        ]

        self.assertEqual([out['code'] for out in outs], ['bad_input'] * 5)
        self.assertEqual(send.calls, [])

    def test_failures_have_their_own_codes_and_never_carry_the_key(self):
        unconfigured = self.answer('mine', {}, FakeGhost(), environ={})
        denied = self.answer('mine', {}, FakeGhost((401, {'errors': []})))
        missing = self.answer('publish', {'id': 'abc123'}, FakeGhost((404, {'errors': []})))
        broken = self.answer('mine', {}, FakeGhost((500, None)))
        down = self.answer('mine', {}, FakeGhost(OSError(f'{KEY_SECRET} refused')))

        self.assertEqual([out['code'] for out in (unconfigured, denied, missing, broken, down)], ['unconfigured', 'denied', 'not_found', 'upstream', 'network'])
        self.assertNotIn(KEY_SECRET, down['error'])


class GhostMcpTest(unittest.TestCase):
    def ask(self, method, params=None, message_id=1):
        return ghost_mcp.reply_to({'jsonrpc': '2.0', 'id': message_id, 'method': method, 'params': params or {}}, {})

    def test_initialize_echoes_the_protocol_and_offers_tools(self):
        result = self.ask('initialize', {'protocolVersion': '2025-03-26'})['result']

        self.assertEqual(result['protocolVersion'], '2025-03-26')
        self.assertEqual((result['capabilities'], result['serverInfo']['name']), ({'tools': {}}, 'ghost-blog'))

    def test_tools_list_names_five_tools_with_closed_schemas(self):
        tools = self.ask('tools/list')['result']['tools']

        self.assertEqual(sorted(one['name'] for one in tools), ['ghost_draft', 'ghost_my_drafts', 'ghost_publish', 'ghost_revise', 'ghost_schedule'])
        self.assertEqual({one['inputSchema']['additionalProperties'] for one in tools}, {False})

    def test_tool_call_returns_the_answer_as_text_and_marks_refusals_as_errors(self):
        result = self.ask('tools/call', {'name': 'ghost_my_drafts', 'arguments': {}})['result']
        answer = json.loads(result['content'][0]['text'])

        self.assertEqual((result['isError'], answer['ok']), (True, False))
        self.assertIn(answer['code'], ('unconfigured', 'network', 'denied'))

    def test_tool_call_maps_the_tool_name_to_its_command(self):
        seen = []

        result = ghost_mcp.call_tool({'name': 'ghost_publish', 'arguments': {'id': 'abc123'}}, {}, answer=lambda *args: seen.append(args) or {'ok': True})

        self.assertEqual(seen, [('publish', {'id': 'abc123'}, {})])
        self.assertEqual(result['isError'], False)

    def test_notifications_get_no_reply_and_unknown_requests_get_errors(self):
        self.assertIsNone(ghost_mcp.reply_to({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, {}))
        self.assertEqual(self.ask('resources/list')['error']['code'], ghost_mcp.METHOD_NOT_FOUND)
        self.assertEqual(self.ask('tools/call', {'name': 'ghost_delete'})['error']['code'], ghost_mcp.INVALID_PARAMS)
        self.assertEqual(self.ask('ping')['result'], {})


if __name__ == '__main__':
    unittest.main()
