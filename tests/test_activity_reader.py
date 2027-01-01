"""Large event pages, exact details, and bounded live snapshots."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bootstrap_graph.activity import ActivityReader, DETAIL_LIMIT, event_detail
from bootstrap_graph.interaction import Interaction


class ActivityReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'events.jsonl'
        self.path.touch()

    def append(self, event):
        with self.path.open('ab') as stream:
            stream.write((json.dumps(event, ensure_ascii=False)+'\n').encode())

    def detail(self, item):
        ref = item['detail']
        return event_detail(self.path, ref['offset'], ref['length'], ref['sha256'])

    def test_large_payloads_do_not_evict_other_rows_and_details_are_exact(self):
        original = dict(event='api_request', time=1, call=1, input_bytes=1_100_000,
                        request={'model': 'fixture', 'input': 'é'*550_000})
        for number in range(7):
            self.append({**original, 'call': number})
        reader = ActivityReader()
        page = reader.page(self.path)
        self.assertEqual(len(page['events']), 7)
        self.assertLess(len(json.dumps(page)), 6000)
        self.assertNotIn('input', page['events'][0]['request'])
        self.assertEqual(self.detail(page['events'][1]), {**original, 'call': 1})
        with patch.object(reader, 'scan', wraps=reader.scan) as scan:
            self.assertEqual(reader.page(self.path), page)
            scan.assert_not_called()

    def test_older_pages_remain_frozen_while_new_events_arrive(self):
        for number in range(1005):
            self.append(dict(event='fixture', time=number))
        reader = ActivityReader()
        latest = reader.page(self.path)
        self.assertEqual(len(latest['events']), 500)
        self.assertEqual(latest['events'][0]['time'], 505)
        cursor = latest['before']
        earlier = reader.page(self.path, cursor)
        self.assertEqual(earlier['events'][0]['time'], 5)
        self.append(dict(event='fixture', time=1005))
        self.assertEqual(reader.page(self.path, cursor), earlier)
        oldest = reader.page(self.path, earlier['before'])
        self.assertEqual(len(oldest['events']), 5)
        self.assertFalse(oldest['has_older'])
        self.assertEqual(reader.page(self.path)['events'][-1]['time'], 1005)
        with self.assertRaises(ValueError):
            reader.page(self.path, 1)

    def test_partial_line_is_retried_and_changed_detail_is_rejected(self):
        self.append(dict(event='fixture', time=1))
        reader = ActivityReader()
        first = reader.page(self.path)
        with self.path.open('ab') as stream:
            stream.write(b'{"event":"next"')
        self.assertEqual(reader.page(self.path), first)
        with self.path.open('ab') as stream:
            stream.write(b'}\n')
        self.assertEqual(reader.page(self.path)['events'][-1]['event'], 'next')
        self.path.write_text('{"event":"replacement"}\n')
        with self.assertRaises(ValueError):
            self.detail(first['events'][0])
        self.assertEqual(reader.page(self.path)['events'][0]['event'], 'replacement')

    def test_oversized_and_malformed_entries_have_explicit_rows(self):
        self.path.write_bytes(b'{"event":"huge","value":"'+b'a'*DETAIL_LIMIT+b'"}\ninvalid\n')
        page = ActivityReader().page(self.path)
        self.assertEqual(len(page['events']), 2)
        self.assertFalse(page['events'][0]['detail']['available'])
        self.assertEqual(page['events'][1]['event'], 'journal_error')
        with self.assertRaises(ValueError):
            self.detail(page['events'][0])

    def test_live_events_are_previews_but_messages_retain_their_text(self):
        channel = Interaction()
        event = dict(event='api_response', response={'status': 'completed',
            'output': 'x'*1_000_000, 'usage': {'total_tokens': 123}}, time=1)
        channel.observe(event)
        self.assertLess(len(json.dumps(channel.snapshot())), 2000)
        self.assertEqual(channel.snapshot()['events'][0]['response']['usage']['total_tokens'], 123)
        self.assertEqual(len(event['response']['output']), 1_000_000)
        channel.observe(dict(event='message_sent', message='long '*200, message_id='a'*32,
                             reply_to=None, time=2))
        self.assertEqual(channel.snapshot()['conversation'][0]['text'], 'long '*200)
