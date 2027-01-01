"""Programmatic control uses the GUI's Host and conversation channel."""
from execution_fixture import request_source
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import quote
from urllib.request import urlopen
from urllib.error import HTTPError
from unittest.mock import patch

from bootstrap_graph.cli import main
from execution_fixture import Model as FrameModel, frame, response
from rdflib import Graph, URIRef
import test_web
from test_web import wait_for


class APIClientTests(unittest.TestCase):
    setUp = test_web.WebTests.setUp
    close = test_web.WebTests.close
    request = test_web.WebTests.request
    post = test_web.WebTests.post

    def test_malformed_recovery_is_reported_through_status_without_starting_model(self):
        self.post('init', {})
        directory = self.panel.home/'.execution'
        directory.mkdir()
        ledger = directory/'session.json'
        ledger.write_text('[]')
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'unused-fixture'}), \
             patch('bootstrap_graph.cli.OpenAIModel') as model:
            self.assertTrue(self.post('start', {})['ok'])
            self.panel.thread.join(5)
            model.assert_not_called()
        status = json.loads(self.request('api/status')[0])
        self.assertFalse(status['active'])
        self.assertEqual(status['exit_code'], 1)
        notices = [event.get('text', '') for event in status['events'] if event['event'] == 'host_notice']
        self.assertTrue(any('Invalid recovery session' in text for text in notices))
        self.assertEqual(ledger.read_text(), '[]')
        self.assertFalse((self.panel.home/'state/current').exists())

    def test_raw_graph_and_queue_acknowledgement_without_starting(self):
        self.post('init', {})
        state = json.loads(self.request('api/state')[0])
        self.assertIn('graph', state)
        self.assertIn('revision', state)
        self.assertFalse((self.panel.home / 'state/current').exists())
        queued = self.post('message', {'text': 'Review the graph'})
        self.assertTrue(queued['ok'])
        self.assertEqual(queued['message']['status'], 'queued')
        status = json.loads(self.request('api/status')[0])
        self.assertEqual(status['conversation'][-1]['id'], queued['message']['id'])
        self.assertFalse(status['active'])
        with self.assertRaises(HTTPError):
            self.request('api/state', headers={'X-Bootstrap-Instance': quote('/different', safe='')})

    def test_headless_request_answer_and_reply_continue_to_completion(self):
        self.post('init', {})
        self.panel.save_configuration('model="test"\n[limits]\nmax_cycles=8\nmin_call_interval=0\n',
                                      self.panel.configuration()['digest'])
        class Model(FrameModel):
            def __init__(self):
                super().__init__([frame('request_message','Which task?'), self.reply, frame()])
            def reply(self, request):
                source=request_source(request)
                assert 'Inspect the entry point' in source
                return response(frame('send_message','Received Inspect the entry point'))
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'dummy'}), \
             patch('bootstrap_graph.cli.OpenAIModel', return_value=Model()):
            self.post('start', {})
            wait_for(lambda: self.panel.channel.pending is not None)
            pending = json.loads(self.request('api/status')[0])['pending']
            self.post('typing', {'id': pending['id']})
            self.post('answer', {'id': pending['id'], 'text': 'Inspect the entry point'})
            self.panel.thread.join(5)
        self.assertFalse(self.panel.thread.is_alive())
        self.assertEqual(self.panel.exit_code, 0)
        snapshot = json.loads(self.request('api/status')[0])
        reply = next(message for message in snapshot['conversation'] if message.get('kind') == 'message')
        self.assertEqual(reply['text'], 'Received Inspect the entry point')
        self.assertIsNone(reply.get('reply_to'))
        self.assertIsNone(snapshot['pending'])
        self.assertEqual(snapshot['result']['reason'], 'model_requested_stop')
        records = json.loads(self.request('api/records')[0])
        saved = json.loads(self.request('api/events?record=' + quote(records[0]['path']))[0])
        self.assertTrue(any(event['event'] == 'human_reply_received' for event in saved))
        self.assertTrue(any(event['event'] == 'message_sent' for event in saved))


class ServerDiscoveryTests(unittest.TestCase):
    def test_json_descriptor_connects_and_stdout_stays_machine_readable(self):
        with tempfile.TemporaryDirectory() as temp:
            process = subprocess.Popen([sys.executable, '-m', 'bootstrap_graph', '--serve', '--json',
                                        '--browse-root', temp], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       text=True)
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    self.assertTrue(selector.select(timeout=10), 'Server did not announce readiness')
                    line = process.stdout.readline()
                descriptor = json.loads(line)
                self.assertEqual(descriptor['event'], 'server_started')
                self.assertEqual(descriptor['api_url'], descriptor['url'] + 'api/')
                self.assertIn('/' + descriptor['token'] + '/', descriptor['url'])
                with urlopen(descriptor['api_url'] + 'status', timeout=3) as stream:
                    self.assertIsNone(json.load(stream)['home'])
                process.send_signal(signal.SIGINT)
                stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertEqual(stdout, '')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate(timeout=5)

    def test_cli_dispatch_passes_json_flag(self):
        with patch('bootstrap_graph.web.serve', return_value=0) as server:
            self.assertEqual(main(['--serve', '--json']), 0)
        self.assertTrue(server.call_args.kwargs['json_output'])
