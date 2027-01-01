"""Exact tool removals and accompanying assertions commit as one graph edit."""
import tempfile
import unittest
from pathlib import Path
from rdflib import Literal, URIRef

from bootstrap_graph.graph_edits import prepare_graph
from bootstrap_graph.worker import parse_graph, state_action
from graph_fixture import process_graph, save_arguments
from execution_fixture import message, tool


class GraphEditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.old = '<urn:item> <urn:summary> "Old \\"quoted\\" text\\nwith a newline", "Another value" .'
        self.initial = self.call('initialize', graph_text=process_graph(extra=self.old+'\n<urn:item> <urn:keep> "Untouched" .'),
                                 base_iri='https://example.test/folder/graph.ttl')

    def call(self, action, **kwargs):
        return state_action({'action': action, 'state_dir': str(self.root/'state'), **kwargs})

    def edit(self, additions='', removals='', state=None):
        state = self.initial if state is None else state
        call = tool('edit_graph', {'message': removals}) if removals else None
        items = ([message(additions)] if additions else []) + ([call] if call else [])
        proposal = prepare_graph(state, items, call)
        return self.call('save_graph', arguments=save_arguments(state, proposal.source))

    def test_exact_replacement_preserves_unselected_values(self):
        saved = self.edit('<urn:item> <urn:summary> "New", "Second" .', self.old)
        graph = parse_graph(saved['graph'])
        self.assertEqual(set(graph.objects(URIRef('urn:item'), URIRef('urn:summary'))), {Literal('New'), Literal('Second')})
        self.assertIn((URIRef('urn:item'), URIRef('urn:keep'), Literal('Untouched')), graph)
        self.assertEqual(saved['parent'], self.initial['revision'])

    def test_relative_terms_keep_saved_base_across_removal(self):
        saved = self.edit('<item> <status> "old" .')
        changed = self.edit('<item> <status> "new" .', '<item> <status> "old" .', saved)
        graph = parse_graph(changed['graph'])
        self.assertEqual(set(graph.objects(URIRef('https://example.test/folder/item'),
                                          URIRef('https://example.test/folder/status'))), {Literal('new')})
        self.assertEqual(changed['base_iri'], self.initial['base_iri'])

    def test_entry_can_change_atomically_with_new_operation(self):
        saved = self.edit('q:Process q:entryPoint <urn:new> . <urn:new> a q:Operation ; q:procedure "New procedure" .',
                          'q:Process q:entryPoint <urn:test:Start> .')
        self.assertIn((URIRef('urn:bootstrap:Process'), URIRef('urn:bootstrap:entryPoint'), URIRef('urn:new')), parse_graph(saved['graph']))

    def test_invalid_replacement_does_not_remove_existing_values(self):
        for additions,removals in [('not turtle', self.old),
                ('q:Process q:entryPoint <urn:undeclared> .', 'q:Process q:entryPoint <urn:test:Start> .'),
                ('<urn:new> <urn:detail> "not saved" .', '<urn:item> <urn:summary> "Wrong old value" .'),
                ('', self.old+'\n[] <urn:value> "anonymous removal" .')]:
            with self.subTest(additions=additions, removals=removals), self.assertRaises(ValueError):
                self.edit(additions, removals)
            self.assertEqual(self.call('read_state'), self.initial)

    def test_same_assertion_cannot_be_added_and_removed(self):
        with self.assertRaisesRegex(ValueError, 'added and removed'):
            self.edit(self.old, self.old)
        self.assertEqual(self.call('read_state'), self.initial)

    def test_stale_edit_is_rejected_by_worker(self):
        saved = self.edit('<urn:New> <urn:value> "First" .')
        with self.assertRaisesRegex(ValueError, 'Revision conflict'):
            self.edit('<urn:New> <urn:value> "Stale" .')
        self.assertEqual(self.call('read_state'), saved)

    def test_blank_node_additions_are_preserved(self):
        saved = self.edit('<urn:item> <urn:detail> [ <urn:value> "retained" ] .')
        self.assertIn('"retained"', saved['graph'])
        self.assertEqual(len(parse_graph(saved['graph'])), len(parse_graph(self.initial['graph']))+2)
