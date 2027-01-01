"""Retained graph roles must never alter the stored Turtle source."""
import copy
import unittest

from bootstrap_graph.message_layout import seed_context, settings, validate_context
from bootstrap_graph.conversation import graph_messages, present


class MessageLayoutTests(unittest.TestCase):
    def setUp(self):
        seed = '@prefix q: <urn:bootstrap:> .\n'
        self.state = dict(graph=seed + 'q:a q:b "🌱" .', revision='r')
        self.context = seed_context(self.state)
        self.context['spans'] = [dict(origin='seed', end=len(seed)),
                                 dict(origin='model', end=len(self.state['graph']), phase='final_answer')]

    def test_roles_preserve_source_and_phase(self):
        for layout, roles in [('document', ['user']), ('segmented_user', ['user','user']),
                              ('assistant_user',['user','assistant']), ('user_assistant',['user','user'])]:
            with self.subTest(layout=layout):
                options = settings(dict(message_layout=layout))
                items = present(graph_messages(self.state, self.context, options), options)
                self.assertEqual([item['role'] for item in items], roles)
                self.assertEqual(''.join(i['content'][0]['text'] for i in items), self.state['graph'])
                self.assertEqual('phase' in items[-1], layout == 'assistant_user')

    def test_labels_are_transport_only(self):
        options = settings(dict(authorship_labels='explicit'))
        raw = graph_messages(self.state, self.context, options)
        before = copy.deepcopy(raw)
        self.assertTrue(present(raw, options)[1]['content'][0]['text'].startswith('# Authorship: model'))
        self.assertEqual(raw, before)

    def test_invalid_origin_offset_or_source_fails_closed(self):
        for change in [dict(origin='other'), dict(end=0), dict(end=True), dict(end=10)]:
            context = copy.deepcopy(self.context)
            context['spans'][1].update(change)
            with self.assertRaises(ValueError):
                validate_context(context, self.state)
        with self.assertRaises(ValueError):
            validate_context(self.context, dict(self.state, graph='changed'))
