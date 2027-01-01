"""Tool edits preserve the source and origins of surviving assertions."""
import unittest
from bootstrap_graph.graph_edits import prepare_graph
from bootstrap_graph.message_layout import seed_context, validate_context
from execution_fixture import SEED, message, tool


class AssertionProvenanceTests(unittest.TestCase):
    def test_edit_and_consolidation_preserve_model_origin(self):
        state = dict(graph=SEED + 'q:Old q:value "old" .\n', revision='first')
        remove = tool('edit_graph', {'message':'q:Old q:value "old" .'})
        edit = prepare_graph(state, [message('q:New q:value "new" .'), remove], remove)
        self.assertNotIn('q:Old', edit.source)
        state = dict(graph=edit.source, revision='next')
        state['_context'] = dict(seed_context(state), spans=edit.spans)
        consolidate = tool('consolidate', {})
        result = prepare_graph(state, [consolidate], consolidate)
        final = dict(graph=result.source, revision='last')
        validate_context(dict(seed_context(final), spans=result.spans), final)
        self.assertEqual(result.spans[-1]['origin'], 'model')
        self.assertIn('q:New', result.source[result.spans[-2]['end']:])

    def test_graph_literals_cannot_assign_host_origin(self):
        proposal = prepare_graph(dict(graph=SEED, revision='first'),
                                 [message('q:New q:origin "host" .')], None)
        self.assertEqual(proposal.spans[-1]['origin'], 'model')
