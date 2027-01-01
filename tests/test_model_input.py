"""The supported adapter preserves the exact API history and leaves caching implicit."""
import copy
import unittest

from bootstrap_graph.provider_tools import ResponsesAdapter
from bootstrap_graph.runtime import OpenAIModel


def text(role, content, **extra):
    return dict(role=role, content=[dict(type='input_text', text=content)], **extra)


class ModelInputTests(unittest.TestCase):
    def setUp(self):
        self.model = OpenAIModel('test-model', 'not-a-key')
        self.addCleanup(self.model.client.close)
        self.adapter = ResponsesAdapter(self.model)

    def test_append_preserves_every_earlier_api_message_and_exact_text(self):
        history = [text('user', '@prefix q: <urn:q:> .\n'),
                   text('assistant', 'q:C q:p "café" .\n', phase='commentary'),
                   text('user', 'Actual result.')]
        original = copy.deepcopy(history)
        first = self.adapter.prepare_request('# Fixed\n', history, 123)
        second = self.adapter.prepare_request('# Fixed\n', history+[text('assistant', 'q:C q:p "new" .\n')], 123)
        self.assertEqual(second['input'][:len(first['input'])], first['input'])
        self.assertEqual(first['input'][1:], history)
        self.assertEqual(history, original)

    def test_consecutive_roles_and_long_messages_are_not_merged_or_chunked(self):
        history = [text('user', 'x'*50000), text('user', 'second'),
                   text('assistant', 'third'), text('assistant', 'fourth')]
        request = self.adapter.prepare_request('fixed', history, 123)
        self.assertEqual([x['role'] for x in request['input']], ['developer','user','user','assistant','assistant'])
        self.assertEqual(request['input'][1:], history)
        self.assertTrue(all(len(x['content'])==1 for x in request['input']))

    def test_tool_results_and_opaque_continuation_items_are_unchanged(self):
        history = [text('user', 'graph'),
                   dict(type='reasoning', id='opaque', encrypted_content='encrypted-test-data'),
                   text('assistant', '<urn:a> <urn:b> <urn:c> .', phase='commentary'),
                   dict(type='custom_tool_call', name='shell', call_id='call', input='printf hi'),
                   dict(type='custom_tool_call_output', call_id='call', output='{"ok":true}'),
                   text('assistant', '<urn:a> <urn:done> true .', phase='final_answer')]
        original = copy.deepcopy(history)
        request = self.adapter.prepare_request('fixed', history, 123)
        self.assertEqual(request['input'][1:], original)
        request['input'][4]['input'] = 'mutated'
        request['tools'][0]['description'] = 'mutated'
        self.assertEqual(history, original)
        again = self.adapter.prepare_request('fixed', history, 123)
        self.assertNotEqual(again['tools'][0]['description'], 'mutated')

    def test_adapter_leaves_caching_to_provider_without_promoting_graph(self):
        history = [text('user', 'source')]
        request = self.adapter.prepare_request('fixed', history, 123)
        self.assertNotIn('instructions', request)
        self.assertNotIn('prompt_cache_options', request)
        self.assertEqual(request['input'], [text('developer', 'fixed'), *history])
        self.assertTrue(all('prompt_cache_breakpoint' not in b for m in request['input'] for b in m['content']))
        self.assertFalse(request['parallel_tool_calls'])
        self.assertEqual(request['max_output_tokens'], 123)

    def test_invalid_history_is_rejected_before_request_preparation(self):
        cases = [None, [], [None], [text('assistant', 'no seed')],
                 [dict(role='user',content='not blocks')],
                 [text('user','seed'), text('developer','unexpected')],
                 [text('user','seed'), text('user','misplaced phase',phase='final_answer')],
                 [text('user','seed'),dict(type='custom_tool_call',name='shell',call_id='unpaired',input='pwd')]]
        for history in cases:
            with self.subTest(history=history), self.assertRaises(ValueError):
                self.adapter.prepare_request('fixed', history, 123)
