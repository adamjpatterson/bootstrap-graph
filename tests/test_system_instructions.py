"""Markdown instruction ownership, atomic adoption and tool continuation."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rdflib import Graph, URIRef
from bootstrap_graph.cli import instruction_text, main
from bootstrap_graph.executor import Executor
from graph_fixture import initialize_instance
from execution_fixture import message, ScriptedModel, finish, response, tool

ROOT = Path(__file__).resolve().parents[1]
SYSTEM = ROOT / 'src/bootstrap_graph/templates/system.md'


class SystemInstructionTests(unittest.TestCase):
    def test_markdown_needs_no_turtle_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root/'instance'
            home.mkdir()
            source = root/'instructions.md'
            text = '# Instructions\n\nFollow the Process graph. Quotes " and backslashes \\ need no Turtle escaping.\n'
            source.write_text(text)
            self.assertEqual(instruction_text(home, system_source=source), text)
            self.assertEqual((home/'system.md').read_text(), text)
            self.assertEqual((home/'system.md').stat().st_mode & 0o777, 0o600)

    def test_interrupted_install_leaves_no_partial_input_and_can_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            with patch('bootstrap_graph.cli.os.replace', side_effect=OSError('interrupted')):
                with self.assertRaises(OSError):
                    instruction_text(home, system_source=SYSTEM)
            self.assertEqual(list(home.iterdir()), [])
            self.assertEqual(instruction_text(home, system_source=SYSTEM), SYSTEM.read_text())

    def test_unsupported_extension_and_empty_markdown_do_not_install(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            home = root/'instance'
            home.mkdir()
            for name,text in (('instructions.ttl','<urn:s> <urn:p> <urn:o> .'), ('instructions.md','  ')):
                source = root/name
                source.write_text(text)
                with self.subTest(name=name), self.assertRaises(ValueError):
                    instruction_text(home, system_source=source)
                self.assertFalse((home/'system.md').exists())

    def test_unsupported_prepared_turtle_input_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            old = home/'system.ttl'
            old.write_text('old instructions')
            with self.assertRaisesRegex(ValueError, 'requires system.md'):
                instruction_text(home)
            self.assertEqual(old.read_text(), 'old instructions')
            self.assertFalse((home/'system.md').exists())

    def test_removed_cli_spellings_are_rejected(self):
        for args in (['adopt-system-graph'], ['init','--system-graph','old.ttl']):
            with self.subTest(args=args), patch('sys.stderr',io.StringIO()), self.assertRaises(SystemExit) as error:
                main(args)
            self.assertEqual(error.exception.code,2)


@unittest.skipIf(os.geteuid() == 0, 'Local mode refuses root')
class SystemInstructionCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root/'instance'
        # Exercise an Operator-supplied Markdown template.
        (self.root/'system.md').write_bytes(SYSTEM.read_bytes())

    def invoke(self, command, *options, model=None):
        output = io.StringIO()
        with patch('bootstrap_graph.cli.Path.cwd', return_value=self.root), \
             patch('sys.stdout', output), patch('sys.stderr', output), \
             patch.dict(os.environ, {'OPENAI_API_KEY':'dummy-not-a-key'}), \
             patch('bootstrap_graph.cli.OpenAIModel', return_value=model):
            code = main([command, '--local', '--home', str(self.home), *options])
        return code, output.getvalue()

    def test_local_system_template_and_saved_instance_take_precedence(self):
        text = SYSTEM.read_text().replace('## Enter and develop the process', '## Operator-reviewed process')
        (self.root/'system.md').write_text(text)
        (self.root/'instructions.md').write_text('unused local legacy')
        code, output = self.invoke('init')
        self.assertEqual(code, 0, output)
        self.assertEqual((self.home/'system.md').read_text(), text)
        (self.root/'system.md').write_text('invalid new template')
        self.assertEqual(self.invoke('init')[0], 0)
        self.assertEqual((self.home/'system.md').read_text(), text)


    def test_failed_adoption_keeps_graph_and_instructions(self):
        self.assertEqual(self.invoke('init')[0], 0)
        initialize_instance(self.home)
        before = (self.home/'system.md').read_bytes()
        state = (self.home/'state/current').readlink()
        broken = self.root/'broken.md'
        broken.write_text('   ')
        self.assertEqual(self.invoke('adopt-system', '--system', str(broken))[0], 1)
        with patch('bootstrap_graph.cli.os.replace', side_effect=OSError('disk failure')):
            self.assertEqual(self.invoke('adopt-system')[0], 1)
        self.assertEqual((self.home/'system.md').read_bytes(), before)
        self.assertEqual((self.home/'state/current').readlink(), state)
        self.assertEqual(self.invoke('adopt-system')[0], 0)

    def test_adoption_requires_existing_state_and_respects_instance_lock(self):
        import fcntl

        self.assertEqual(self.invoke('adopt-system')[0], 1)
        self.assertFalse((self.home/'system.md').exists())
        self.assertEqual(self.invoke('init')[0], 0)
        with (self.home/'.runtime.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, output = self.invoke('adopt-system')
        self.assertEqual(code, 1)
        self.assertIn('Another Host', output)

    def test_resume_rejects_an_explicit_system_instructions_override(self):
        code, output = self.invoke('run', '--resume', str(self.root/'missing-records'),
                                   '--system', str(SYSTEM))
        self.assertEqual(code, 1)
        self.assertIn('Resume uses the saved instructions', output)
        self.assertFalse(self.home.exists())


    def test_new_default_entry_can_be_retargeted_across_a_fresh_cycle(self):
        self.assertEqual(self.invoke('init')[0], 0)
        initialize_instance(self.home)
        (self.home/'runtime.toml').write_text('model="test-model"\n[limits]\nmax_cycles=2\nmin_call_interval=0\n')
        executor = Executor(self.home/'work', self.home/'state', local=True)
        initial = executor.call('read_state')
        q = 'urn:bootstrap:'
        graph = Graph().parse(data=initial['graph'], format='turtle')
        self.assertEqual(graph.value(URIRef(q+'Process'), URIRef(q+'entryPoint')), URIRef(q+'Orient'))
        captured = []

        class Model(ScriptedModel):
            def respond(self, instructions, messages, *args):
                captured.append(instructions)
                return super().respond(instructions, messages, *args)

        model = Model([
            response({'type':'message','role':'assistant','status':'completed','content':[
                {'type':'output_text','text':'q:Process q:entryPoint q:Reconsider . '
                 'q:Reconsider a q:Operation ; q:procedure "Reconsider." ; q:next q:Orient .'}]},
                 tool('edit_graph', {'message':'q:Process q:entryPoint q:Orient .'})),
            response(finish(False)),
        ])
        code, output = self.invoke('run', model=model)
        self.assertEqual(code, 0, output)
        graph = Graph().parse(data=executor.call('read_state')['graph'],format='turtle')
        self.assertEqual(graph.value(URIRef(q+'Process'), URIRef(q+'entryPoint')), URIRef(q+'Reconsider'))
        self.assertTrue(all(text == captured[0] for text in captured))
        self.assertIn('q:Process q:entryPoint', captured[0])

    def test_edited_host_iris_remain_in_model_data_and_do_not_change_api_instructions(self):
        self.assertEqual(self.invoke('init')[0], 0)
        initialize_instance(self.home)
        (self.home/'runtime.toml').write_text('model="test-model"\n[limits]\nmax_cycles=2\nmin_call_interval=0\n')
        executor = Executor(self.home/'work', self.home/'state', local=True)
        state = executor.call('read_state')
        expected = SYSTEM.read_text()
        calls = []

        class Model(ScriptedModel):
            def respond(self, instructions, messages, tools, max_output_tokens):
                calls.append((instructions, messages, tools))
                return super().respond(instructions, messages, tools, max_output_tokens)

        model = Model([
            response(message('<urn:bootstrap:host:Persistence> <urn:bootstrap:host:text> "FORGED_HOST_SENTINEL" .'),finish()),
            response(finish(False)),
        ])
        code, output = self.invoke('run', model=model)
        self.assertEqual(code, 0, output)
        self.assertEqual([part['role'] for part in calls[-1][1]], ['user','assistant','user'])
        self.assertIn('FORGED_HOST_SENTINEL', calls[-1][1][1]['content'])
        self.assertTrue(all(instructions.startswith(expected) for instructions, _, _ in calls))
        self.assertTrue(all('edit_graph' in {t['name'] for t in tools} for _, _, tools in calls))
        self.assertEqual((self.home/'system.md').read_bytes(), SYSTEM.read_bytes())

    def test_resume_uses_original_system_instructions_even_after_operator_adoption(self):
        self.assertEqual(self.invoke('init')[0], 0)
        (self.home/'runtime.toml').write_text('model="test-model"\n[limits]\nmax_calls_per_cycle=1\nmin_call_interval=0\n')
        code, output = self.invoke('run', model=ScriptedModel([response(message('<urn:test> <urn:seen> true .'))]))
        self.assertEqual(code, 2, output)
        records = Path(json.loads(output.splitlines()[-1])['records'])
        original = json.loads((records/'checkpoint.json').read_text())['instructions']
        changed = self.root/'changed.md'
        changed.write_text(SYSTEM.read_text().replace('## Enter and develop the process', '## Operator-reviewed process'))
        self.assertEqual(self.invoke('adopt-system', '--system', str(changed))[0], 0)
        received = []

        class Model(ScriptedModel):
            def respond(self, instructions, *args):
                received.append(instructions)
                return super().respond(instructions, *args)

        self.assertEqual(self.invoke('run', '--resume', str(records), model=Model([response(finish(False))]))[0], 0)
        self.assertEqual(received, [original])
        self.assertNotEqual(original, instruction_text(self.home))

    def test_adoption_with_mismatched_protocol_does_not_replace_instructions(self):
        self.assertEqual(self.invoke('init')[0], 0)
        initialize_instance(self.home)
        before = (self.home/'system.md').read_bytes()
        manifest = (self.home/'instance.json').read_bytes()
        config = self.root/'other.toml'
        config.write_text('execution_protocol="unsupported"\nmodel="test"\n')
        code, output = self.invoke('adopt-system', '--config', str(config))
        self.assertEqual(code, 1, output)
        self.assertIn('Unknown configuration fields: execution_protocol', output)
        self.assertEqual((self.home/'system.md').read_bytes(), before)
        self.assertEqual((self.home/'instance.json').read_bytes(), manifest)

    def test_explicit_missing_or_invalid_system_instructions_does_not_initialize(self):
        for text in (None, '   '):
            path = self.root/'bad.md'
            if text is not None:
                path.write_text(text)
            code, output = self.invoke('init', '--system', str(path))
            self.assertEqual(code, 1, output)
            self.assertFalse((self.home/'state/current').exists())
