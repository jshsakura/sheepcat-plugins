"""news-desk 플러그인의 동작과 MCP 서버를 시험한다. 쓰는 법: python3 -m unittest tests/test_news_desk.py"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'plugins' / 'news-desk' / 'server'))

import news_desk as tool  # noqa: E402
import news_mcp  # noqa: E402

TOKEN = 'a' * 40
ENV = {'CONTENT_ENGINE_URL': 'https://engine.example.com/', 'CONTENT_ENGINE_TOKEN': TOKEN}
NO_FILE = Path('/nonexistent/news.env')
BASE = 'https://engine.example.com'


class FakeEngine:
    """요청을 적어 두고 정해 둔 답을 차례로 준다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, method, url, headers, body, timeout):
        self.calls.append({'method': method, 'url': url, 'headers': headers, 'body': body, 'timeout': timeout})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sent(self):
        return [(call['method'], call['url'].removeprefix(BASE)) for call in self.calls]


def draft(**changes):
    base = {'id': 7, 'original_title': 'Original', 'translated_title': '번역 제목', 'source_name': 'ign', 'status': 'draft',
            'translation_progress': 100, 'translation_error': None, 'ghost_url': None, 'created_at': '2026-12-26T01:00:00', 'translated_at': None}
    return {**base, **changes}


def answer(command, params, send, environ=ENV):
    return tool.answer_for(command, params, environ, send=send, env_file=NO_FILE)


class NewsDeskTest(unittest.TestCase):
    def test_sources_join_schedule_run_state_and_auto_pipeline_by_name(self):
        send = FakeEngine(
            (200, {'collectors': [{'name': 'ign', 'category': 'game-news', 'enabled': True, 'cron_expression': '*/30 * * * *', 'applied': True},
                                  {'name': 'steam', 'category': 'free-games', 'enabled': False}], 'beat_last_seen': '2026-12-26T01:00:00'}),
            (200, [{'name': 'ign', 'last_run': '2026-12-26T00:30:00', 'last_status': 'success', 'items_collected': 4, 'is_running': False}]),
            (200, {'ign': {'enabled': True, 'cron_expression': None}}),
        )

        out = answer('sources', {'category': 'game-news'}, send)

        self.assertEqual((out['ok'], len(out['sources'])), (True, 1))
        row = out['sources'][0]
        self.assertEqual((row['name'], row['enabled'], row['cron'], row['collected'], row['auto_pipeline']), ('ign', True, '*/30 * * * *', 4, True))
        self.assertEqual(send.calls[0]['headers']['Authorization'], f'Bearer {TOKEN}')

    def test_source_set_keeps_the_current_switch_when_only_the_cron_changes(self):
        send = FakeEngine(
            (200, {'collectors': [{'name': 'ign', 'enabled': True}]}),
            (200, {'name': 'ign', 'enabled': True, 'cron_expression': '0 * * * *', 'applied': False}),
        )

        out = answer('source_set', {'name': 'ign', 'cron': '0 * * * *'}, send)

        self.assertEqual(send.sent(), [('GET', '/api/automation/collectors'), ('PUT', '/api/automation/collectors/ign')])
        self.assertEqual(send.calls[1]['body'], {'enabled': True, 'cron_expression': '0 * * * *'})
        self.assertEqual((out['ok'], out['cron'], out['applied']), (True, '0 * * * *', False))

    def test_source_set_turns_the_auto_pipeline_on_without_touching_the_schedule(self):
        send = FakeEngine((200, {'collector_name': 'ign', 'auto_pipeline_enabled': True}))

        out = answer('source_set', {'name': 'ign', 'auto_pipeline': True}, send)

        self.assertEqual(send.sent(), [('PUT', '/api/blog/pipeline/auto-toggle')])
        self.assertEqual((out['ok'], out['auto_pipeline']), (True, True))

    def test_source_set_refuses_bad_names_and_empty_changes_before_any_request(self):
        for params in ({'name': 'ign'}, {'name': '../admin', 'enabled': True}, {'name': 'ign', 'enabled': 'yes'}):
            send = FakeEngine()

            out = answer('source_set', params, send)

            self.assertEqual((out['ok'], out['code'], len(send.calls)), (False, 'bad_input', 0))

    def test_collect_runs_one_collector_or_all_of_them(self):
        one = FakeEngine((200, {'collector': 'ign', 'message': '시작', 'started_at': '2026-12-26T01:00:00'}))
        every = FakeEngine((200, {'started': ['reddit'], 'skipped_due_to_daily_limit': [], 'message': '1개'}))

        first = answer('collect', {'name': 'ign', 'limit': 8}, one)
        second = answer('collect', {}, every)

        self.assertEqual((one.sent(), one.calls[0]['body']), ([('POST', '/api/collectors/ign/run')], {'limit': 8}))
        self.assertEqual((every.sent(), every.calls[0]['body']), ([('POST', '/api/collectors/run-all')], {}))
        self.assertEqual((first['collector'], second['started']), ('ign', ['reddit']))

    def test_a_collector_that_is_already_running_answers_busy_with_the_engine_reason(self):
        send = FakeEngine((409, {'detail': 'ign 수집기가 이미 실행 중입니다'}))

        out = answer('collect', {'name': 'ign'}, send)

        self.assertEqual((out['ok'], out['code'], out['error']), (False, 'busy', 'ign 수집기가 이미 실행 중입니다'))

    def test_items_send_only_the_filters_that_were_given(self):
        send = FakeEngine((200, {'items': [{'id': 3, 'type': 'post', 'source': 'ign', 'title': 'T' * 400, 'is_selected': True}], 'total': 1, 'page': 2, 'total_pages': 2}))

        out = answer('items', {'source': 'ign', 'page': 2}, send)

        self.assertEqual(send.sent(), [('GET', '/api/blog/sources?post_source=ign&page=2&page_size=20')])
        self.assertEqual((out['items'][0]['id'], out['items'][0]['drafted'], len(out['items'][0]['title']), out['total_pages']), (3, True, 255, 2))

    def test_make_drafts_translates_what_it_created_when_asked(self):
        send = FakeEngine((200, {'created_count': 2, 'drafts': [draft(id=7), draft(id=8)]}), (200, {'task_id': 't1', 'draft_count': 2, 'status': 'started'}))

        out = answer('make_drafts', {'ids': [3, 4], 'translate': True}, send)

        self.assertEqual(send.calls[0]['body'], {'sources': [{'type': 'post', 'id': 3}, {'type': 'post', 'id': 4}]})
        self.assertEqual(send.calls[1]['body'], {'draft_ids': [7, 8]})
        self.assertEqual((out['created_count'], out['translation']['draft_count']), (2, 2))

    def test_make_drafts_does_not_translate_when_nothing_was_created(self):
        send = FakeEngine((200, {'created_count': 0, 'drafts': []}))

        out = answer('make_drafts', {'ids': [3], 'translate': True}, send)

        self.assertEqual((out['ok'], out['created_count'], len(send.calls), 'translation' in out), (True, 0, 1, False))

    def test_draft_lists_leave_the_body_out_and_one_draft_clips_it(self):
        long_body = '가' * 9000
        listing = FakeEngine((200, [draft(translated_content=long_body, translation_error='e' * 900)]))
        single = FakeEngine((200, draft(translated_content=long_body, editorial_diagnostics={'spec': 'x' * 5000, 'score': 1})))

        rows = answer('drafts', {'status': 'working'}, listing)
        one = answer('draft', {'id': 7}, single)

        self.assertEqual(listing.sent(), [('GET', '/api/blog/drafts?status=working&limit=15&offset=0')])
        self.assertEqual(('body' in rows['drafts'][0], len(rows['drafts'][0]['error'])), (False, 300))
        self.assertEqual((len(one['body']), one['body_chars'], one['diagnostics']), (8000, 9000, {'keys': ['score', 'spec']}))

    def test_draft_edit_sends_only_the_changed_fields(self):
        send = FakeEngine((200, draft(translated_title='새 제목')))

        out = answer('draft_edit', {'id': 7, 'title': ' 새 제목 ', 'tags': ['게임']}, send)

        self.assertEqual((send.sent(), send.calls[0]['body']), ([('PUT', '/api/blog/drafts/7')], {'translated_title': '새 제목', 'tags': ['게임']}))
        self.assertEqual((out['ok'], out['title']), (True, '새 제목'))

    def test_publish_stays_a_ghost_draft_unless_public_is_asked(self):
        hidden = FakeEngine((200, {'draft_id': 7, 'ghost_post_id': 'g1', 'ghost_url': 'https://blog.example.com/p/1/', 'status': 'draft'}))
        shown = FakeEngine((200, {'draft_id': 7, 'ghost_post_id': 'g1', 'ghost_url': 'https://blog.example.com/x/', 'status': 'published'}))

        first = answer('publish', {'id': 7}, hidden)
        second = answer('publish', {'id': 7, 'public': True}, shown)

        self.assertEqual(hidden.sent(), [('POST', '/api/blog/drafts/7/publish?status=draft')])
        self.assertEqual(shown.sent(), [('POST', '/api/blog/drafts/7/publish?status=published')])
        self.assertEqual((first['public'], second['public'], second['status']), (False, True, 'published'))
        self.assertGreater(shown.calls[0]['timeout'], tool.TIMEOUT_SECONDS)

    def test_a_publish_the_engine_blocks_carries_the_reason_back(self):
        send = FakeEngine((400, {'detail': '본문이 2,000자에 못 미칩니다'}))

        out = answer('publish', {'id': 7, 'public': True}, send)

        self.assertEqual((out['ok'], out['code'], out['error']), (False, 'bad_input', '본문이 2,000자에 못 미칩니다'))

    def test_pipeline_ends_at_a_ghost_draft_unless_told_otherwise(self):
        send = FakeEngine((200, {'pipeline_count': 1, 'tasks': [{'source': 'ign', 'task_id': 't'}], 'status': 'started'}))

        out = answer('pipeline', {'sources': ['ign'], 'limit': 3}, send)

        self.assertEqual(send.calls[0]['body'], {'sources': ['ign'], 'limit': 3, 'publish_status': 'draft'})
        self.assertEqual((out['ok'], out['end']), (True, 'draft'))

    def test_job_run_and_runs_use_the_job_key(self):
        run = FakeEngine((200, {'job': 'ign-collector', 'task': 'x', 'task_id': 't', 'label': 'IGN'}))
        listed = FakeEngine((200, [{'job_key': 'ign-collector', 'status': 'failure', 'error': 'boom', 'started_at': '2026-12-26T01:00:00'}]))

        first = answer('job_run', {'key': 'ign-collector'}, run)
        second = answer('runs', {'status': 'failure', 'limit': 5}, listed)

        self.assertEqual(run.sent(), [('POST', '/api/automation/jobs/ign-collector/run')])
        self.assertEqual(listed.sent(), [('GET', '/api/automation/runs?limit=5&status=failure')])
        self.assertEqual((first['label'], second['runs'][0]['error']), ('IGN', 'boom'))

    def test_failures_map_to_codes_and_never_carry_the_token(self):
        cases = (
            ((401, {'detail': '유효하지 않은 인증 토큰입니다'}), 'denied'), ((404, {'detail': '없음'}), 'not_found'),
            ((503, {'detail': '워커가 응답하지 않습니다'}), 'upstream'), ((200, None), 'upstream'), (OSError(f'refused {TOKEN}'), 'network'),
            ((422, {'detail': [{'msg': 'Field required'}]}), 'bad_input'),
        )
        for reply, code in cases:
            out = answer('status', {}, FakeEngine(reply))

            self.assertEqual((out['ok'], out['code']), (False, code))
            self.assertNotIn(TOKEN, json.dumps(out))

    def test_missing_or_malformed_settings_answer_unconfigured(self):
        for environ in ({}, {'CONTENT_ENGINE_URL': 'engine.example.com', 'CONTENT_ENGINE_TOKEN': TOKEN}, {'CONTENT_ENGINE_URL': BASE, 'CONTENT_ENGINE_TOKEN': 'a b'}):
            send = FakeEngine()

            out = answer('status', {}, send, environ)

            self.assertEqual((out['ok'], out['code'], len(send.calls)), (False, 'unconfigured', 0))

    def test_settings_fall_back_to_the_env_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            env_file = Path(folder) / 'news.env'
            env_file.write_text(f'# 주석\nCONTENT_ENGINE_URL="{BASE}"\nCONTENT_ENGINE_TOKEN={TOKEN}\n', encoding='utf-8')

            self.assertEqual(tool.settings_of({}, env_file), (BASE, TOKEN))


class NewsMcpTest(unittest.TestCase):
    def test_every_tool_has_a_command_and_every_command_has_a_tool(self):
        commands = sorted(command for command, _ in news_mcp.TOOLS.values())

        self.assertEqual(commands, sorted(tool.COMMANDS))

    def test_tools_list_names_start_with_news_and_declare_closed_schemas(self):
        listed = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, ENV)['result']['tools']

        self.assertEqual(len(listed), len(tool.COMMANDS))
        self.assertTrue(all(item['name'].startswith('news_') and item['inputSchema']['additionalProperties'] is False for item in listed))
        self.assertTrue(all(set(item['inputSchema']['required']) <= set(item['inputSchema']['properties']) for item in listed))

    def test_a_tool_call_returns_the_answer_as_json_text_and_flags_refusals(self):
        message = {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': {'name': 'news_publish', 'arguments': {'id': 'x'}}}

        result = news_mcp.reply_to(message, ENV)['result']

        self.assertEqual((result['isError'], json.loads(result['content'][0]['text'])['code']), (True, 'bad_input'))

    def test_unknown_tools_and_methods_are_rpc_errors_and_notifications_get_no_reply(self):
        unknown = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'nope'}}, ENV)
        method = news_mcp.reply_to({'jsonrpc': '2.0', 'id': 4, 'method': 'nope'}, ENV)

        self.assertEqual((unknown['error']['code'], method['error']['code']), (news_mcp.INVALID_PARAMS, news_mcp.METHOD_NOT_FOUND))
        self.assertIsNone(news_mcp.reply_to({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, ENV))


if __name__ == '__main__':
    unittest.main()
