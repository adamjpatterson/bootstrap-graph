"""Packaged tool descriptions are explicit, frozen per invocation and checked on Resume."""
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from bootstrap_graph.cli import main
from bootstrap_graph.execution_errors import ContextConflict
from bootstrap_graph.instance import initialize_manifest
from bootstrap_graph.provider_tools import DESCRIPTION_DIRECTORY, ResponsesAdapter, tools
from bootstrap_graph.execution import Runtime, load_resume
from bootstrap_graph.runtime import Journal, Limits
from execution_fixture import Model, Worker, response, tool

NAMES = ('shell', 'edit_graph', 'send_message', 'request_message', 'consolidate', 'stop', 'wait')


class DescriptionFixture:
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.directory = self.root/'tools'
        shutil.copytree(DESCRIPTION_DIRECTORY, self.directory)


class ToolDescriptionTests(DescriptionFixture, unittest.TestCase):
    def test_seven_explicit_files_supply_descriptions_without_changing_schemas(self):
        definitions = tools()
        self.assertEqual([definition['name'] for definition in definitions], list(NAMES))
        self.assertEqual({path.name for path in DESCRIPTION_DIRECTORY.iterdir()}, {name+'.md' for name in NAMES})
        for index,definition in enumerate(definitions):
            with self.subTest(tool=definition['name']):
                name = definition['name']
                self.assertEqual(definition['description'], (DESCRIPTION_DIRECTORY/(name+'.md')).read_text().removesuffix('\n'))
                self.assertTrue(definition['description'].strip())
                if index < 4:
                    self.assertEqual({key:value for key,value in definition.items() if key!='description'},
                                     dict(name=name,type='custom',format={'type':'text'}))
                else:
                    self.assertEqual({key:value for key,value in definition.items() if key!='description'},
                                     dict(name=name,type='function',strict=True,parameters=dict(
                                         type='object',properties={},required=[],additionalProperties=False)))

    def test_local_files_do_not_override_packaged_descriptions(self):
        baseline = tools()
        (self.root/'tools').rename(self.root/'local-tools')
        (self.root/'shell.md').write_text('Do something different.')
        (self.root/'templates/tools').mkdir(parents=True)
        for name in NAMES:
            (self.root/'templates/tools'/(name+'.md')).write_text('Local override.')
        with patch('pathlib.Path.cwd', return_value=self.root):
            self.assertEqual(tools(), baseline)

    def test_unregistered_files_are_not_tools(self):
        (self.directory/'unregistered.md').write_text('Run an unregistered command.')
        with patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',self.directory):
            self.assertEqual([item['name'] for item in tools()], list(NAMES))
        call = dict(type='custom_tool_call',name='unregistered',call_id='unknown',input='anything')
        _,_,error = ResponsesAdapter.output_items(response(call),set())
        self.assertIn('Unknown free-form tool',error)

    def test_missing_empty_invalid_and_unreadable_descriptions_fail_clearly(self):
        shell = self.directory/'shell.md'
        baseline = shell.read_bytes()
        with patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',self.directory):
            for invalid in (None, b'', b' \n\t', b'bad\x00text', b'\xff'):
                with self.subTest(invalid=invalid):
                    if invalid is None:shell.unlink()
                    else:shell.write_bytes(invalid)
                    with self.assertRaisesRegex(ValueError,'shell.*shell.md'):
                        ResponsesAdapter(Mock())
                    shell.write_bytes(baseline)
            original = Path.read_text
            def deny(path,*args,**kwargs):
                if path == shell:raise PermissionError('denied')
                return original(path,*args,**kwargs)
            with patch.object(Path,'read_text',deny), self.assertRaisesRegex(ValueError,'shell.md.*PermissionError'):
                tools()

    def test_markdown_is_loaded_verbatim_apart_from_one_final_newline(self):
        text = '# Shell\n\nRun raw code.\n\n```sh\nprintf "hello"\n```\n'
        (self.directory/'shell.md').write_text(text)
        with patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',self.directory):
            self.assertEqual(tools()[0]['description'],text.removesuffix('\n'))


class ToolDescriptionRuntimeTests(DescriptionFixture, unittest.TestCase):
    def make_runtime(self, model, limits=None):
        self.index += 1
        journal = Journal(self.home/'records'/str(self.index))
        journal.start(self.home)
        journal.event('configuration',local=True)
        return Runtime(model,self.worker,'fixed instructions',journal,
                             limits or Limits(max_calls=8,max_calls_per_cycle=8,max_cycles=4),
                             instance_home=self.home,emit=lambda _:None)

    def setUp(self):
        super().setUp()
        self.home = self.root/'instance'
        self.home.mkdir()
        initialize_manifest(self.home)
        self.worker = Worker(self.home)
        self.index = 0

    def test_one_snapshot_survives_file_edits_requests_and_consolidation(self):
        initial = tools()
        def first(request):
            self.assertEqual(request['tools'],initial)
            (self.directory/'shell.md').write_text('Changed after first request.')
            (self.directory/'wait.md').unlink()
            return response(tool('shell', {'command':'fixture command'}))
        def second(request):
            self.assertEqual(request['tools'],initial)
            return response(tool('consolidate', {}))
        def third(request):
            self.assertEqual(request['tools'],initial)
            return response(tool('stop', {}))
        model = Model([first,second,third])
        with patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',self.directory), \
             patch('bootstrap_graph.provider_tools.tools',wraps=tools) as loader:
            runtime = self.make_runtime(model)
            self.assertEqual(runtime.run()['status'],'stopped')
            self.assertEqual(loader.call_count,1)
            self.assertEqual(runtime.session['tools'],initial)
            runtime.adapter.tool_definitions()[0]['description'] = 'mutated copy'
            self.assertEqual(runtime.adapter.tool_definitions(),initial)
        self.assertEqual(len(self.worker.calls),1)
        self.assertEqual(len(model.requests),3)

    def test_changed_definitions_block_resume_and_start_before_replaying_actions(self):
        with patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',self.directory):
            first = self.make_runtime(Model([tool('shell',{'command':'once'})]),Limits(max_calls=1))
            self.assertEqual(first.run()['reason'],'run_call_limit')
            resume = load_resume(first.journal.directory,self.worker,'test-model',True,
                                        base_url=Model.base_url)
            ledger = first.path.read_bytes()
            state = self.worker.call('read_state')
            (self.directory/'shell.md').write_text('Different tool instructions.')
            for saved in (resume,None):
                with self.subTest(resume=saved is not None):
                    model = Model([])
                    runtime = self.make_runtime(model)
                    with self.assertRaisesRegex(ContextConflict,'Tool definitions changed'):
                        runtime.run(resume=saved)
                    self.assertEqual(model.requests,[])
                    self.assertEqual(first.path.read_bytes(),ledger)
                    self.assertEqual(self.worker.call('read_state'),state)
                    self.assertEqual(len(self.worker.calls),1)


@unittest.skipIf(os.geteuid()==0,'Local mode refuses root')
class ToolDescriptionCLITests(unittest.TestCase):
    def test_missing_description_closes_client_and_reports_error_without_model_request(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            home = root/'instance'
            (root/'tools').mkdir()
            model = Mock()
            model.model = 'test-model'
            model.reasoning_effort = None
            output = io.StringIO()
            with patch('sys.stdout',output), patch('sys.stderr',io.StringIO()), \
                 patch.dict(os.environ,{'OPENAI_API_KEY':'dummy-key'}):
                self.assertEqual(main(['init','--local','--home',str(home)]),0)
                output.seek(0);output.truncate()
                with patch('bootstrap_graph.cli.OpenAIModel',return_value=model), \
                     patch('bootstrap_graph.provider_tools.DESCRIPTION_DIRECTORY',root/'tools'):
                    self.assertEqual(main(['run','--local','--home',str(home),'--json']),1)
            error = json.loads(output.getvalue())
            self.assertEqual(error['status'],'error')
            self.assertIn('shell.md',error['error']['message'])
            model.prepare_request.assert_not_called()
            model.respond_request.assert_not_called()
            model.client.close.assert_called_once()
            records = list((home/'records').glob('*/record.json'))
            self.assertEqual(len(records),1)
            self.assertEqual(json.loads(records[0].read_text())['status'],'error')
            self.assertFalse((home/'.execution/session.json').exists())
