"""Interrupted bookkeeping must preserve results without repeating external actions."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bootstrap_graph.cli import main
from bootstrap_graph.execution import Runtime, load_resume
from bootstrap_graph.instance import initialize_manifest
from bootstrap_graph.records import summarize
from bootstrap_graph.runtime import Journal, Limits
from execution_fixture import Model, Worker, message, response, tool


class Crash(BaseException):
    pass


class FailedShell(Worker):
    def call(self, action, arguments=None):
        result = super().call(action, arguments)
        if action == 'shell':
            result.update(returncode=7, stderr='fixture failure')
        return result


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.new_instance()

    def new_instance(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        initialize_manifest(self.home)
        self.worker = FailedShell(self.home)
        self.index = 0

    def runtime(self, model, fault=None):
        self.index += 1
        journal = Journal(self.home/'records'/str(self.index))
        journal.start(self.home)
        journal.event('configuration', local=True)
        return Runtime(model, self.worker, 'Fixture instructions', journal,
                       Limits(max_calls=4, max_cycles=4), instance_home=self.home,
                       emit=lambda _: None, fault=fault)

    def test_committed_results_are_reconciled_once_after_each_publication_boundary(self):
        for stage in ('transaction_completed', 'journal_event_saved', 'journal_published'):
            with self.subTest(stage=stage):
                # A new directory avoids reusing any prior trial's recovery state.
                self.new_instance()
                def fault(current):
                    if current == stage:
                        raise Crash()
                first = self.runtime(Model([lambda req: response(
                    message('q:Finding q:value 1 .'), tool('shell', {'command': 'fixture'}))]), fault)
                with self.assertRaises(Crash):
                    first.run()
                saved = json.loads(first.path.read_text())
                self.assertIsNone(saved['pending'])
                second = self.runtime(Model([tool('stop', {})]))
                self.assertEqual(second.run()['status'], 'stopped')
                third = self.runtime(Model([tool('stop', {})]))
                self.assertEqual(third.run()['status'], 'stopped')
                rows = [json.loads(line) for line in first.journal.path.read_text().splitlines()]
                results = [row for row in rows if row['event'] == 'tool_result']
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0]['result']['result']['returncode'], 7)
                self.assertEqual(sum(row['event'] == 'exchange_commit' for row in rows), 1)
                summary = summarize({'path': str(first.journal.directory)})
                self.assertEqual(summary['failures']['counts']['command_failures'], 1)
                self.assertEqual(len(self.worker.calls), 1)
                self.assertIsNone(json.loads(first.path.read_text()).get('outbox'))

    def test_known_prepublication_phases_recover_without_repeating_shell(self):
        for stage in ('graph_intent_saved', 'graph_saved', 'graph_commit_recorded',
                      'outcome_saved', 'exchange_closed'):
            with self.subTest(stage=stage):
                self.new_instance()
                def fault(current):
                    if current == stage:
                        raise Crash()
                first = self.runtime(Model([lambda req: response(
                    message('q:Finding q:value 1 .'), tool('shell', {'command': 'fixture'}))]), fault)
                with self.assertRaises(Crash):
                    first.run()
                recovered = self.runtime(Model([]))
                recovered.load()
                recovered.advance()
                recovered.advance()
                self.assertEqual(len(self.worker.calls), 1)
                self.assertIsNone(recovered.session['pending'])
                self.assertIsNone(recovered.session['outbox'])
                self.assertEqual(recovered.model.requests, [])

    def test_damaged_publication_evidence_blocks_new_work_without_repair(self):
        for damage in ('partial', 'conflicting', 'missing', 'truncated', 'duplicate'):
            with self.subTest(damage=damage):
                self.new_instance()
                def fault(stage):
                    if stage == 'transaction_completed':
                        raise Crash()
                first = self.runtime(Model([tool('shell', {'command': 'fixture'})]), fault)
                with self.assertRaises(Crash):
                    first.run()
                pending = json.loads(first.path.read_text())['outbox']
                path = first.journal.path
                if damage == 'missing':
                    path.unlink()
                elif damage == 'truncated':
                    path.write_bytes(b'')
                elif damage == 'partial':
                    with path.open('ab') as stream:
                        stream.write(b'{"event":')
                else:
                    event = copy.deepcopy(pending['events'][0])
                    if damage == 'conflicting':
                        event['result']['result']['returncode'] = 0
                    with path.open('a') as stream:
                        stream.write(json.dumps(event) + '\n')
                        if damage == 'duplicate':
                            stream.write(json.dumps(event) + '\n')
                before = path.read_bytes() if path.exists() else None
                ledger = first.path.read_bytes()
                model = Model([])
                with self.assertRaises(ValueError):
                    self.runtime(model).run()
                self.assertEqual(first.path.read_bytes(), ledger)
                self.assertEqual(path.read_bytes() if path.exists() else None, before)
                self.assertEqual(model.requests, [])
                self.assertEqual(len(self.worker.calls), 1)

    def test_resume_streams_journal_instead_of_reading_all_payloads_at_once(self):
        first = self.runtime(Model([tool('shell', {'command': 'fixture'})]))
        first.limits.max_calls = 1
        self.assertEqual(first.run()['reason'], 'run_call_limit')
        first.journal.event('fixture', payload='x' * 1_000_000)
        original = Path.read_text
        def read_text(path, *args, **kwargs):
            if path.name == 'events.jsonl':
                raise AssertionError('Resume must stream its journal')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'read_text', read_text):
            saved = load_resume(first.journal.directory, self.worker, first.model.model, True,
                                base_url=first.model.base_url)
        self.assertEqual(saved['session'], first.session)

    def test_invalid_nested_session_is_rejected_without_mutating_it(self):
        first = self.runtime(Model([]))
        first.load()
        original = copy.deepcopy(first.session)
        mutations = [dict(version=1), dict(cycle=True), dict(calls=-1), dict(seen_calls=[{}]),
                     dict(pending={}), dict(outbox={}), dict(delivered_human=[None]),
                     dict(context=[]), dict(options=[]), dict(active_inputs=[None]),
                     dict(history=[dict(role='user', content=[dict(type='input_text', text=None)])])]
        for mutation in mutations:
            with self.subTest(field=next(iter(mutation))):
                first.path.write_text(json.dumps({**copy.deepcopy(original), **mutation}))
                before = first.path.read_bytes()
                model = Model([])
                with self.assertRaises(ValueError):
                    self.runtime(model).run()
                self.assertEqual(first.path.read_bytes(), before)
                self.assertEqual(model.requests, [])
                self.assertEqual(self.worker.calls, [])

    def test_invalid_checkpoint_fields_are_rejected_before_worker_reads(self):
        first = self.runtime(Model([tool('shell', {'command': 'fixture'})]))
        first.limits.max_calls = 1
        first.run()
        checkpoint = first.journal.directory/'checkpoint.json'
        original = json.loads(checkpoint.read_text())
        for mutation in (dict(session=[]), dict(reason=[]), dict(instructions=None),
                         dict(ledger=42), dict(cycle=True), dict(state_format=2)):
            with self.subTest(field=next(iter(mutation))):
                checkpoint.write_text(json.dumps({**copy.deepcopy(original), **mutation}))
                before = checkpoint.read_bytes()
                with patch.object(self.worker, 'call', wraps=self.worker.call) as worker:
                    with self.assertRaises(ValueError):
                        load_resume(first.journal.directory, self.worker, first.model.model, True,
                                    base_url=first.model.base_url)
                    worker.assert_not_called()
                self.assertEqual(checkpoint.read_bytes(), before)

    def test_already_present_events_are_synced_before_publication_is_cleared(self):
        def fault(stage):
            if stage == 'journal_published':
                raise Crash()
        first = self.runtime(Model([tool('shell', {'command': 'fixture'})]), fault)
        with self.assertRaises(Crash):
            first.run()
        publication = json.loads(first.path.read_text())['outbox']
        before = first.journal.path.read_bytes()
        synced = []
        fsync = os.fsync
        def sync(descriptor):
            synced.append(os.fstat(descriptor).st_ino)
            return fsync(descriptor)
        with patch('bootstrap_graph.runtime.os.fsync', sync):
            Journal.reopen(first.journal.directory).publish(publication)
        self.assertIn(first.journal.path.stat().st_ino, synced)
        self.assertIn(first.journal.directory.stat().st_ino, synced)
        self.assertEqual(first.journal.path.read_bytes(), before)


@unittest.skipIf(os.geteuid() == 0, 'Local worker refuses root')
class MalformedRecoveryTests(unittest.TestCase):
    def test_malformed_session_produces_json_error_without_modifying_evidence(self):
        for value in ([], None, 'damaged', 42, {}):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary)
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(['init', '--local', '--home', str(home)]), 0)
                (home/'runtime.toml').write_text('model="fixture"\n')
                directory = home/'.execution'
                directory.mkdir()
                ledger = directory/'session.json'
                ledger.write_text(json.dumps(value))
                before = ledger.read_bytes()
                model = Model([])
                with patch('bootstrap_graph.cli.OpenAIModel', return_value=model) as constructor, \
                     patch.dict(os.environ, {'OPENAI_API_KEY': 'unused-fixture'}), \
                     patch('sys.stdout', new_callable=io.StringIO) as output, \
                     patch('sys.stderr', new_callable=io.StringIO):
                    self.assertEqual(main(['run', '--local', '--home', str(home), '--json']), 1)
                result = json.loads(output.getvalue())
                self.assertEqual(result['status'], 'error')
                self.assertIn('session', result['error']['message'].lower())
                self.assertEqual(model.requests, [])
                constructor.assert_not_called()
                self.assertEqual(ledger.read_bytes(), before)
                self.assertFalse((home/'state/current').exists())

    def test_nonobject_checkpoint_is_rejected_before_reading_worker_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'checkpoint.json'
            path.write_text('[]')
            executor = unittest.mock.Mock()
            with self.assertRaisesRegex(ValueError, 'checkpoint'):
                load_resume(path.parent, executor, 'fixture', True)
            executor.call.assert_not_called()
            self.assertEqual(path.read_text(), '[]')
