"""Worker saves preserve exact source and compare the complete prior identity."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from bootstrap_graph.worker import state_action
from graph_fixture import process_graph, save_arguments

GRAPH = process_graph(extra='<urn:test:Start> <urn:test:next> <urn:test:Act> .')


class StateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state_dir = self.root/'state'
        (self.root/'graph.ttl').write_text(GRAPH)
        self.initial = self.action('initialize', graph_path=str(self.root/'graph.ttl'))

    def action(self, action, **kwargs):
        return state_action({'action': action, 'state_dir': str(self.state_dir), **kwargs})

    def save(self, source=None, state=None, **overrides):
        args = save_arguments(self.initial if state is None else state, source)
        args.update(overrides)
        return self.action('save_graph', arguments=args)

    def test_save_and_reinitialization_preserve_exact_current_source(self):
        source = process_graph('urn:Start', '# retained formatting\n<urn:a> <urn:b> "café" .')
        new = self.save(source)
        self.assertEqual(new['parent'], self.initial['revision'])
        self.assertNotEqual(new['revision'], self.initial['revision'])
        self.assertEqual(new['graph'], source)
        self.assertTrue(new['transaction_id'])
        self.assertEqual(self.action('initialize', graph_path='missing'), new)
        self.assertEqual(len(list((self.state_dir/'revisions').iterdir())), 2)

    def test_broken_current_link_is_not_reinitialized(self):
        current = self.state_dir/'current'
        current.unlink()
        current.symlink_to('revisions/missing')
        revisions = set((self.state_dir/'revisions').iterdir())
        with self.assertRaisesRegex(ValueError, 'Active state link is broken'):
            self.action('initialize', graph_path=str(self.root/'graph.ttl'))
        self.assertEqual(current.readlink(), Path('revisions/missing'))
        self.assertEqual(set((self.state_dir/'revisions').iterdir()), revisions)
        current.unlink()
        current.symlink_to(Path('revisions')/self.initial['revision'])
        self.assertEqual(self.action('read_state'), self.initial)

    def test_rejected_save_does_not_create_a_revision(self):
        before = set((self.state_dir/'revisions').iterdir())
        cases = [dict(source='broken'), dict(expected_revision='stale'),
                 dict(expected_digest='wrong'), dict(expected_base='https://wrong.test/'),
                 dict(transaction_id=''), dict(transaction_id=None), dict(transaction_id='x'*161)]
        for overrides in cases:
            with self.subTest(overrides=overrides), self.assertRaises(Exception):
                self.save(**overrides)
            self.assertEqual(self.action('read_state'), self.initial)
            self.assertEqual(set((self.state_dir/'revisions').iterdir()), before)
        args = save_arguments(self.initial)
        del args['expected_base']
        with self.assertRaisesRegex(ValueError, 'Source conflict'):
            self.action('save_graph', arguments=args)

    def test_save_accepts_shared_blank_nodes_and_renamed_entry(self):
        source = process_graph('urn:New', '<urn:New> <urn:uses> [ <urn:detail> "retained" ] .')
        new = self.save(source)
        self.assertEqual(new['graph'], source)

    def test_failure_before_pointer_switch_preserves_previous_graph(self):
        from bootstrap_graph import worker
        original = worker.os.replace
        def fail_current(source, target):
            if Path(target).name == 'current':
                raise OSError('simulated disk error')
            return original(source, target)
        with patch.object(worker.os, 'replace', side_effect=fail_current):
            with self.assertRaisesRegex(OSError, 'simulated disk error'):
                self.save(process_graph('urn:Updated'))
        self.assertEqual(self.action('read_state'), self.initial)

    def test_invalid_external_edit_is_rejected(self):
        (self.state_dir/'current/graph.ttl').write_text('broken')
        with self.assertRaises(Exception):
            self.action('read_state')

    def test_changed_source_with_same_revision_is_rejected(self):
        path = self.state_dir/'current/graph.ttl'
        path.write_text(self.initial['graph']+'\n<urn:external> <urn:edit> true .\n')
        before = path.read_text()
        with self.assertRaisesRegex(ValueError, 'Source conflict'):
            self.save(process_graph('urn:Stale'))
        self.assertEqual(path.read_text(), before)

    def test_entry_contract_rejects_invalid_graphs_without_saving(self):
        valid = process_graph()
        cases = [valid.replace('q:Process q:entryPoint <urn:test:Start> .', ''),
                 valid+'q:Process q:entryPoint <urn:Second> .',
                 valid.replace('q:entryPoint <urn:test:Start>', 'q:entryPoint "Start"'),
                 valid.replace('a q:Operation', 'a q:SomethingElse'),
                 valid.replace('"Carry out the fixture task."', '""'),
                 valid.replace('"Carry out the fixture task."', 'q:NonLiteral'),
                 valid+'<urn:test:Start> q:procedure "Second procedure" .',
                 valid.replace('q:entryPoint <urn:test:Start>', 'q:entryPoint []')]
        for source in cases:
            with self.subTest(source=source), self.assertRaises(ValueError):
                self.save(source)
            self.assertEqual(self.action('read_state'), self.initial)

    def test_unknown_state_operation_preserves_current(self):
        with self.assertRaisesRegex(ValueError, 'Unknown state operation'):
            self.action('obsolete_operation', arguments={})
        self.assertEqual(self.action('read_state'), self.initial)
