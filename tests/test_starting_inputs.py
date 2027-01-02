"""Public starting-input workflows, preservation, conflicts and recovery."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rdflib import Graph, URIRef
from rdflib.namespace import RDFS
from bootstrap_graph.inputs import operate, preview, selected, directory
from bootstrap_graph.cli import main
from bootstrap_graph.worker import read_graph_input
from bootstrap_graph.web import Panel
from execution_fixture import ScriptedModel, response, finish


@unittest.skipIf(os.geteuid() == 0, 'Local mode refuses root')
class StartingInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root/'one'

    def op(self, action='show', **kwargs):
        return operate(self.home, local=True, action=action, **kwargs)

    def save(self, value=None):
        current = self.op()
        return self.op('save', value=value or current['inputs'], expected=current['digest'])

    def initialize(self):
        current = self.save()
        return self.op('initialize', expected=current['digest'])

    def test_read_has_no_effect_invalid_draft_survives_and_cannot_initialize(self):
        current = self.op()
        self.assertFalse(self.home.exists())
        value = {**current['inputs'], 'graph': 'not turtle!'}
        saved = self.save(value)
        self.assertFalse(saved['valid'])
        with self.assertRaisesRegex(ValueError, 'Validate|Invalid'):
            self.op('initialize', expected=saved['digest'])
        self.assertEqual(self.op()['inputs']['graph'], 'not turtle!')
        self.assertFalse((self.home/'initial-graph.ttl').exists())
        self.assertFalse((self.home/'runtime.toml').exists())

    def test_stale_digest_and_initialized_graph_are_protected(self):
        current = self.op()
        saved = self.save()
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.op('save', value=current['inputs'], expected=current['digest'])
        ready = self.op('initialize', expected=saved['digest'])
        self.assertTrue(ready['initialized'])
        self.assertEqual(json.loads((self.home/'instance.json').read_text())['instance_format'],5)
        with self.assertRaisesRegex(ValueError, 'read-only'):
            self.op('save', value={**ready['inputs'], 'graph': ready['inputs']['graph']+'\n<urn:x> <urn:y> 1 .'}, expected=ready['digest'])
        self.assertFalse((self.home/'state/current').exists())

    def test_purpose_and_explicit_base_survive_initialization(self):
        initial = self.op()
        text = 'Investigate "quoted" ideas.\nAlso café and \\paths.'
        value = preview(initial['inputs'], text)['inputs']
        saved = self.save(value)
        self.op('initialize', expected=saved['digest'])
        graph = Graph().parse(self.home/'initial-graph.ttl', format='turtle')
        self.assertEqual(str(graph.value(URIRef('urn:bootstrap:Purpose'), RDFS.comment)), text)
        graph.parse(data='<urn:test> <urn:artifact> <probe.txt> .', format='turtle', publicID=initial['inputs']['base_iri'])
        self.assertEqual(str(graph.value(URIRef('urn:test'), URIRef('urn:artifact'))), (self.home/'work/probe.txt').as_uri())

    def test_instruction_revisions_apply_on_start_and_preserve_original(self):
        ready = self.initialize()
        original = (self.home/'system.md').read_bytes()
        saved = self.save({**ready['inputs'], 'system': '# New system\nUse the graph.', 'contract': 'Custom contract.'})
        self.assertNotEqual(selected(self.home)['inputs']['system'], saved['inputs']['system'])
        applied = self.op('apply', expected=saved['digest'])
        self.assertEqual(len(applied['revisions']), 2)
        self.assertEqual((self.home/'system.md').read_bytes(), original)
        old = self.op(revision=ready['selected_revision'])
        self.assertEqual(old['inputs']['system'].encode('utf-8'), original)
        with self.assertRaisesRegex(ValueError, 'digest'):
            self.op(revision='../selected')
        captured = []
        class Model(ScriptedModel):
            def respond(self, instructions, messages, *args):
                captured.append(instructions)
                return super().respond(instructions, messages, *args)
        output = io.StringIO()
        with patch('sys.stdout', output), patch('sys.stderr', output), patch.dict(os.environ, {'OPENAI_API_KEY':'dummy'}), patch('bootstrap_graph.cli.OpenAIModel', return_value=Model([response(finish(False))])):
            code = main(['run', '--home', str(self.home), '--local', '--json'])
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(captured, ['# New system\nUse the graph.\n\nCustom contract.'])
        records = list((self.home/'records').glob('*/events.jsonl'))
        configuration = next(json.loads(line) for line in records[0].read_text().splitlines() if json.loads(line)['event']=='configuration')
        self.assertEqual(configuration['input_revision'], applied['selected_revision'])

    def test_prepared_file_instance_changes_format_only_on_explicit_apply(self):
        output=io.StringIO()
        with patch('sys.stdout',output), patch('sys.stderr',output):
            self.assertEqual(main(['init','--local','--home',str(self.home)]),0,output.getvalue())
        manifest=self.home/'instance.json';original=manifest.read_bytes()
        ready=self.op()
        self.assertEqual(manifest.read_bytes(),original)
        self.assertEqual(json.loads(original)['instance_format'],4)
        saved=self.save({**ready['inputs'],'contract':'Reviewed contract.'})
        self.assertEqual(manifest.read_bytes(),original)
        self.op('apply',expected=saved['digest'])
        self.assertEqual(json.loads(manifest.read_text())['instance_format'],5)

    def test_revisioned_seed_is_not_replaced_by_an_external_file_edit(self):
        ready=self.initialize()
        (self.home/'initial-graph.ttl').write_text('Unreviewed external change')
        self.assertEqual(Panel(self.home,local=True).state()['graph'],ready['installed']['graph'])
        from bootstrap_graph.cli import initialize_state
        from bootstrap_graph.executor import Executor
        state=initialize_state(self.home,Executor(self.home/'work',self.home/'state',local=True),prepared=True)
        self.assertEqual(len(Graph().parse(data=state['graph'],format='turtle')),41)
        (self.home/'initial-graph.ttl').unlink()
        self.assertFalse(self.op()['editable']['graph'])

    def test_clone_contains_only_inputs_and_preserves_source_base(self):
        ready = self.initialize()
        (self.home/'secret.txt').write_text('not copied')
        target = self.root/'two'
        result = self.op('clone', expected=ready['digest'], target=target)
        self.assertFalse(result['initialized'])
        other = operate(target, local=True)
        self.assertEqual(other['inputs'], ready['inputs'])
        self.assertEqual([p.name for p in target.iterdir()], ['.inputs'])
        with self.assertRaises(FileExistsError):
            self.op('clone', expected=ready['digest'], target=target)
        self.assertEqual(self.op()['digest'], ready['digest'])

    def test_partial_initialization_recovers_same_bundle(self):
        saved = self.save()
        from bootstrap_graph import cli
        original = cli.atomic_write
        def interrupt(path, data):
            if path.name == 'initial-graph.ttl':
                raise OSError('interrupted')
            return original(path, data)
        with patch('bootstrap_graph.cli.atomic_write', side_effect=interrupt), self.assertRaisesRegex(OSError, 'interrupted'):
            self.op('initialize', expected=saved['digest'])
        current = self.op()
        self.assertTrue(current['initialization_pending'])
        self.assertFalse(Panel(self.home,local=True).configuration()['ready'])
        self.assertTrue((directory(self.home)/'initializing.json').exists())
        recovered = self.op('initialize', expected=current['digest'])
        self.assertTrue(recovered['initialized'])
        self.assertFalse((directory(self.home)/'initializing.json').exists())

    def test_saved_invalid_graph_blocks_only_apply_not_draft_storage(self):
        ready = self.initialize()
        saved = self.save({**ready['inputs'], 'system': ''})
        self.assertFalse(saved['valid'])
        revision = selected(self.home)['revision']
        with self.assertRaisesRegex(ValueError, 'Invalid'):
            self.op('apply', expected=saved['digest'])
        self.assertEqual(selected(self.home)['revision'], revision)

    def test_resume_keeps_saved_instructions_after_new_revision_is_applied(self):
        self.initialize()
        (self.home/'runtime.toml').write_text('model="test-model"\n[limits]\nmax_calls_per_cycle=1\nmin_call_interval=0\n')
        from execution_fixture import message
        output=io.StringIO()
        with patch('sys.stdout',output), patch('sys.stderr',output), patch.dict(os.environ,{'OPENAI_API_KEY':'dummy'}), patch('bootstrap_graph.cli.OpenAIModel',return_value=ScriptedModel([response(message('<urn:x> <urn:seen> true .'))])):
            code=main(['run','--home',str(self.home),'--local','--json'])
        self.assertEqual(code,2,output.getvalue())
        result=json.loads(output.getvalue().splitlines()[-1]);records=Path(result['records'])
        original=json.loads((records/'checkpoint.json').read_text())['instructions']
        ready=self.op();saved=self.save({**ready['inputs'],'system':'New instructions for Start only.'})
        self.op('apply',expected=saved['digest'])
        captured=[]
        class Model(ScriptedModel):
            def respond(self,instructions,*args):
                captured.append(instructions)
                return super().respond(instructions,*args)
        output=io.StringIO()
        with patch('sys.stdout',output), patch('sys.stderr',output), patch.dict(os.environ,{'OPENAI_API_KEY':'dummy'}), patch('bootstrap_graph.cli.OpenAIModel',return_value=Model([response(finish(False))])):
            code=main(['run','--home',str(self.home),'--local','--resume',str(records),'--json'])
        self.assertEqual(code,0,output.getvalue())
        self.assertEqual(captured,[original])

    def test_pending_draft_requires_disposition_before_start(self):
        self.initialize()
        ready=self.op();self.save({**ready['inputs'],'contract':'Unapplied contract.'})
        output=io.StringIO()
        with patch('sys.stdout',output), patch('sys.stderr',output), patch.dict(os.environ,{'OPENAI_API_KEY':'dummy'}), patch('bootstrap_graph.cli.OpenAIModel') as model:
            code=main(['run','--home',str(self.home),'--local','--json'])
        self.assertEqual(code,1,output.getvalue());model.assert_not_called()
        current=self.op();self.op('discard',expected=current['digest'])
        self.assertFalse(self.op()['pending_changes'])

    def test_missing_selected_revision_does_not_fall_back_to_old_instructions(self):
        self.initialize()
        (directory(self.home)/'selected.json').unlink()
        with self.assertRaisesRegex(ValueError,'Missing selected instruction revision'):
            self.op()
        self.assertFalse(Panel(self.home,local=True).configuration()['ready'])

    def test_symlink_storage_refused(self):
        self.home.mkdir()
        elsewhere = self.root/'elsewhere';elsewhere.mkdir()
        (self.home/'.inputs').symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Operator-owned'):
            self.op()
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_custom_seed_purpose_preserves_effective_base(self):
        original = self.op()['inputs']
        seed = self.root/'seed.ttl';seed.write_text(original['graph'])
        result = read_graph_input({'graph_path':str(seed), 'state_dir':str(self.root/'state'), 'purpose':'New purpose'})
        graph = Graph().parse(data=result['graph']+'\n<urn:x> <urn:y> <artifact.txt> .', format='turtle')
        self.assertEqual(str(graph.value(URIRef('urn:x'), URIRef('urn:y'))), (self.home/'work/artifact.txt').as_uri())

    def test_cli_json_workflow_and_panel_use_same_draft(self):
        self.save()
        output=io.StringIO()
        with patch('sys.stdout',output):
            self.assertEqual(main(['inputs','--home',str(self.home),'--local','--json']),0)
        current=json.loads(output.getvalue())
        panel=Panel(self.home,local=True)
        self.assertEqual(panel.input_operation()['digest'],current['digest'])
        panel.input_operation('initialize',{'digest':current['digest']})
        self.assertTrue(panel.input_operation()['initialized'])
