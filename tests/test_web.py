"""Control-panel integration and fresh-context interaction contracts, without paid calls."""
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch

from execution_fixture import message

from bootstrap_graph.cli import main
from bootstrap_graph.interaction import Interaction
from bootstrap_graph.runtime import Journal, Limits
from bootstrap_graph.execution import Runtime, load_resume
from bootstrap_graph.web import Panel, PanelServer, graph_error_page
from bootstrap_graph.viewer import render
from execution_fixture import MemoryExecutor, ScriptedModel, response, tool, finish


def wait_for(predicate, seconds=5):
    deadline = time.monotonic()+seconds
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError('Timed out waiting for condition')


class InteractionTests(unittest.TestCase):
    def test_questions_match_ids_and_preserve_literal_answers(self):
        channel = Interaction()
        result = []
        thread = threading.Thread(target=lambda: result.append(channel.ask('Question?', 0)))
        thread.start()
        try:
            wait_for(lambda: channel.pending is not None)
            with self.assertRaises(ValueError):
                channel.answer('stale', 'wrong')
            channel.answer(channel.pending['id'], 'hello\n<script>literal</script>')
            thread.join(2)
            self.assertEqual(result, [{'status': 'answered', 'answer': 'hello\n<script>literal</script>'}])
            self.assertIsNone(channel.pending)
        finally:
            channel.stop(); thread.join(2)

    def test_timeout_typing_and_stop_unblock_question(self):
        channel = Interaction()
        self.assertEqual(channel.ask('Question?', .01), {'status': 'timeout', 'answer': None})
        result = []
        thread = threading.Thread(target=lambda: result.append(channel.ask('Wait?', .03)))
        thread.start()
        try:
            wait_for(lambda: channel.pending is not None)
            channel.answer(channel.pending['id'], typing=True)
            time.sleep(.05)
            self.assertTrue(thread.is_alive())
            channel.stop(); thread.join(2)
            self.assertEqual(result, [{'status': 'unavailable', 'answer': None}])
        finally:
            channel.stop(); thread.join(2)

    def test_message_delivery_status_and_bounded_snapshot(self):
        channel = Interaction()
        message = channel.enqueue('Remember this')
        self.assertEqual(channel.snapshot()['conversation'][0]['status'], 'queued')
        self.assertEqual(channel.peek()[0]['id'], message['id'])
        channel.acknowledge([message['id']])
        channel.observe({'event':'human_message_delivered','message_id':message['id']})
        self.assertEqual(channel.snapshot()['conversation'][0]['status'], 'delivered')
        snapshot = channel.snapshot()
        snapshot['conversation'][0]['text'] = 'changed'
        self.assertEqual(channel.snapshot()['conversation'][0]['text'], 'Remember this')
        self.assertEqual(channel.snapshot(after=channel.sequence)['events'], [])
        self.assertEqual(channel.peek(), [])
        with self.assertRaises(ValueError):
            channel.enqueue(' ')








@unittest.skipIf(os.geteuid()==0,'Local mode refuses root')
class WebTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.panel=Panel(Path(self.temp.name)/'instance',local=True)
        self.server=PanelServer(self.panel)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.panel.channel.stop()
        if self.panel.thread:
            self.panel.thread.join(5)
        self.server.shutdown();self.server.server_close();self.thread.join(2)

    def request(self,path='',data=None,headers=None):
        hdr={'X-Bootstrap-Token':self.server.token}
        if headers:
            hdr.update(headers)
        content=json.dumps(data).encode() if data is not None else None
        request=Request(self.server.url+path,data=content,headers=hdr)
        try:
            with urlopen(request,timeout=5) as result:
                return result.read(),result.headers
        except HTTPError as error:
            error.close()
            raise

    def post(self,path,data):
        return json.loads(self.request('api/'+path,data)[0])

    def test_starting_input_routes_preserve_drafts_and_reject_other_instance(self):
        before=json.loads(self.request('api/inputs')[0])
        draft={**before['inputs'],'graph':'not valid Turtle'}
        saved=self.post('inputs/save',{'inputs':draft,'digest':before['digest']})
        self.assertFalse(saved['valid'])
        with self.assertRaises(HTTPError):
            self.post('init',{})  # Legacy initialization must not ignore a saved draft.
        self.assertFalse((self.panel.home/'initial-graph.ttl').exists())
        with self.assertRaises(HTTPError):
            self.request('api/inputs/discard',{'digest':saved['digest']},{'X-Bootstrap-Instance':'/wrong'})
        reset=self.post('inputs/reset',{'digest':saved['digest']})
        ready=self.post('inputs/initialize',{'digest':reset['digest']})
        self.assertTrue(ready['initialized'])
        self.assertEqual(ready['editable']['graph'],False)
        self.assertEqual(len(ready['tools']),7)
        html=self.post('inputs/preview',{'inputs':ready['inputs'],'include_graph':True})['preview_html']
        self.assertIn('Starting Process graph',html)

    def test_configuration_rejects_unsupported_system_input_without_replacing_it(self):
        self.panel.home.mkdir(parents=True, exist_ok=True)
        old = self.panel.home/'system.ttl'
        old.write_text('unsupported prepared instructions')
        configuration = self.panel.configuration()
        self.assertFalse(configuration['ready'])
        self.assertIn('requires system.md', configuration['execution_error'])
        self.assertEqual([item['name'] for item in configuration['inventory']],
                         ['instance.json', 'runtime.toml', 'system.md', 'initial-graph.ttl'])
        self.assertEqual(old.read_text(), 'unsupported prepared instructions')
        self.assertFalse((self.panel.home/'system.md').exists())

    def test_assets_loopback_tokens_and_cross_origin_rejection(self):
        body,headers=self.request()
        self.assertIn(b'Bootstrap Graph',body)
        self.assertEqual(self.server.server_address[0],'127.0.0.1')
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertIn(b'function refreshGraph',self.request('app.js')[0])
        asset,headers=self.request('activity-table.js')
        self.assertIn(b'class ActivityTable',asset)
        self.assertIn('text/javascript',headers['Content-Type'])
        for hdr in ({'X-Bootstrap-Token':'wrong'},{'Origin':'https://other.test'}, {'Host':'evil.test'}):
            with self.subTest(hdr=hdr),self.assertRaises(HTTPError) as caught:
                self.request('api/init',{},hdr)
            caught.exception.close()
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.server.origin+'/api/status')
        caught.exception.close()

    def test_failure_counts_and_filters_cover_complete_record(self):
        from urllib.parse import urlencode
        self.post('init',{})
        journal=Journal(self.panel.home/'records'/'failures')
        journal.start(self.panel.home)
        journal.event('api_error',cycle=1,call=1)
        for i in range(600):journal.event('fixture',time=i)
        journal.event('stopped',reason='model_requested_stop',calls=2)
        journal.finish('stopped')
        route='api/activity?'+urlencode(dict(record=str(journal.directory),failure='api_failures'))
        page=json.loads(self.request(route)[0])
        self.assertEqual(len(page['events']),1)
        self.assertEqual(page['events'][0]['event'],'api_error')
        self.assertEqual(page['failures']['counts']['api_failures'],1)
        self.assertEqual(page['outcome']['reason'],'model_requested_stop')
        with self.assertRaises(HTTPError):self.request('api/activity?'+urlencode(dict(record=str(journal.directory),failure='unused')))
        with self.assertRaises(HTTPError):self.request('api/activity?'+urlencode(dict(record='/etc/passwd',failure='api_failures')))

    def test_activity_io_does_not_hold_the_panel_control_lock(self):
        from urllib.parse import quote
        self.post('init', {})
        journal = Journal(self.panel.home/'records'/'activity-lock-fixture')
        journal.start(self.panel.home)
        journal.event('fixture')
        journal.finish('stopped')
        record = quote(str(journal.directory))
        for route, target in [('activity', 'bootstrap_graph.web.ActivityReader.page'),
                              ('event', 'bootstrap_graph.web.event_detail')]:
            with self.subTest(route=route):
                entered, release, control_done = threading.Event(), threading.Event(), threading.Event()
                errors = []
                def slow_read(*args, **kwargs):
                    entered.set()
                    if not release.wait(5):
                        raise RuntimeError('Test read was not released')
                    return {'events': []}
                def read():
                    try:
                        self.request('api/'+route+'?record='+record)
                    except Exception as error:
                        errors.append(error)
                def message():
                    try:
                        self.post('message', {'text': 'Control request during journal read'})
                    except Exception as error:
                        errors.append(error)
                    finally:
                        control_done.set()
                with patch(target, side_effect=slow_read):
                    reader = threading.Thread(target=read)
                    control = threading.Thread(target=message)
                    reader.start()
                    try:
                        self.assertTrue(entered.wait(2))
                        control.start()
                        self.assertTrue(control_done.wait(1), 'Activity read blocked a control request')
                    finally:
                        release.set(); reader.join(3)
                        if control.ident is not None:
                            control.join(3)
                self.assertEqual(errors, [])

    def test_init_config_conflicts_and_worker_graph_preview(self):
        self.post('init',{'purpose':'Synthetic control panel check'})
        self.assertFalse((self.panel.home/'state/current').exists())
        graph,headers=self.request('api/graph')
        self.assertIn(b'Synthetic control panel check',graph)
        self.assertEqual(headers['Content-Type'],'text/html; charset=utf-8')
        configuration=json.loads(self.request('api/config')[0])
        saved=self.post('config',{'text':'model="test"\n[limits]\nmax_cycles=8\nmin_call_interval=0\n', 'digest':configuration['digest']})
        self.assertEqual(saved['digest'],self.panel.configuration()['digest'])
        with self.assertRaises(HTTPError):
            self.post('config',{'text':'model="other"','digest':configuration['digest']})
        with self.assertRaises(HTTPError):
            self.post('config',{'text':'unknown=1','digest':self.panel.configuration()['digest']})
        self.assertIn('model="test"',self.panel.configuration()['text'])

    def test_real_host_run_human_answer_logs_and_message_delivery(self):
        self.post('init',{})
        self.panel.save_configuration('model="test"\n[limits]\nmax_cycles=8\nmin_call_interval=0\n',self.panel.configuration()['digest'])
        self.post('message',{'text':'Hello from browser'})
        model=ScriptedModel([response(tool('request_message',{'message':'Which fixture?'})),response(finish(False))])
        with patch.dict(os.environ,{'OPENAI_API_KEY':'dummy-secret'}),patch('bootstrap_graph.cli.OpenAIModel',return_value=model):
            self.post('start',{})
            wait_for(lambda:self.panel.channel.pending is not None)
            with self.assertRaises(HTTPError):
                self.post('select',{'home':str(Path(self.temp.name)/'other')})
            with self.assertRaises(HTTPError):
                self.post('config',{'text':'model="changed"','digest':self.panel.configuration()['digest']})
            pending=self.panel.channel.snapshot()['pending']
            self.post('answer',{'id':pending['id'],'text':'Fixture A'})
            self.panel.thread.join(5)
        self.assertEqual(self.panel.exit_code,0)
        self.assertEqual(self.panel.channel.result['reason'],'model_requested_stop')
        self.assertTrue(any(part['role']=='user' and 'Hello from browser' in part['content'] for part in model.requests[0]))
        self.assertTrue(any(part['role']=='tool' and 'Fixture A' in part['content'] for part in model.requests[1]))
        records=json.loads(self.request('api/records')[0])
        self.assertEqual(records[0]['status'], 'stopped')
        self.assertIsInstance(records[0]['created_at'], (int, float))
        from urllib.parse import quote
        events=json.loads(self.request('api/events?record='+quote(records[0]['path']))[0])
        self.assertTrue(any(e['event']=='human_message_delivered' for e in events))
        self.assertNotIn('dummy-secret',json.dumps(events))
        activity=json.loads(self.request('api/activity?record='+quote(records[0]['path']))[0])
        self.assertEqual(len(activity['events']),len(events))
        from urllib.parse import urlencode
        ref=activity['events'][0]['detail']
        detail=json.loads(self.request('api/event?'+urlencode(dict(record=records[0]['path'],
            offset=ref['offset'],length=ref['length'],sha256=ref['sha256'])))[0])
        self.assertEqual(detail,events[0])
        for route in ('api/activity?record=/etc/passwd', 'api/event?record=/etc/passwd&offset=0&length=1'):
            with self.assertRaises(HTTPError):
                self.request(route)
        self.assertTrue(self.panel.state()['revision'])
        with self.assertRaises(HTTPError):
            self.request('api/events?record=/etc/passwd')

    def test_legacy_graph_error_is_readable_and_does_not_migrate_state(self):
        self.panel.initialize()
        state=self.panel.home/'state'
        revision=state/'revisions/old'
        revision.mkdir(parents=True)
        (revision/'metadata.json').write_text('{"revision":"old","parent":null}')
        (revision/'graph.ttl').write_text((self.panel.home/'initial-graph.ttl').read_text())
        (revision/'bootstrap.md').write_text('Historical bootstrap')
        (state/'current').symlink_to('revisions/old')
        before={p.name:p.read_bytes() for p in revision.iterdir()}
        try:
            urlopen(self.server.url+'api/graph',timeout=5)
            self.fail('Legacy graph should report an error')
        except HTTPError as error:
            with error:
                body=error.read().decode()
                self.assertIn('text/html',error.headers['Content-Type'])
                self.assertEqual(error.code,400)
        self.assertIn('Graph unavailable',body)
        self.assertIn('Unsupported state format',body)
        self.assertIn('Configuration',body)
        self.assertIn('initialize an instance',body)
        self.assertIn('saved graph has not been changed',body)
        self.assertNotIn('{"error":',body)
        self.assertEqual({p.name:p.read_bytes() for p in revision.iterdir()},before)
        self.assertEqual((state/'current').resolve(),revision)

    def test_saved_graph_revision_is_available_to_the_panel(self):
        self.panel.initialize()
        self.panel.save_configuration('model="test"\n[limits]\nmax_cycles=8\nmin_call_interval=0\n',self.panel.configuration()['digest'])
        model = ScriptedModel([response(
            message('<urn:fixture:new> <urn:fixture:label> "Added by test" .'), finish(False))])
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'dummy'}), patch(
                'bootstrap_graph.cli.OpenAIModel', return_value=model):
            self.post('start', {})
            self.panel.thread.join(10)
        self.assertFalse(self.panel.thread.is_alive())
        self.assertEqual(self.panel.exit_code,0)
        state=self.panel.state()
        self.assertIn('Added by test',state['graph'])
        self.assertEqual(self.panel.snapshot()['revision'],state['revision'])
        self.assertIn(b'Added by test',self.request('api/graph')[0])

    def test_cli_serve_dispatch_and_invalid_flag_combinations(self):
        with patch('bootstrap_graph.web.serve',return_value=0) as serve:
            self.assertEqual(main(['--serve','--port','12345']),0)
            self.assertTrue(serve.call_args.kwargs['local'])
            self.assertFalse(serve.call_args.kwargs['open_browser'])
        with patch('sys.stderr',io.StringIO()),self.assertRaises(SystemExit):
            main(['run','--serve'])
        with patch('sys.stderr',io.StringIO()),self.assertRaises(SystemExit):
            main(['init','--port','12345'])


class ViewerTests(unittest.TestCase):
    def test_graph_error_diagnostics_are_escaped(self):
        html=graph_error_page(ValueError('<script>alert(1)</script>'))
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)

    def test_embedded_graph_cannot_end_the_script_element(self):
        graph='<urn:s> <urn:p> "</script><script>alert(1)</script>" .'
        html=render(graph,'Synthetic graph')
        self.assertNotIn('"</script><script>alert(1)</script>"',html)
        self.assertIn('\\u003c/script',html)
        self.assertNotIn('__GRAPH_DATA__',html)
