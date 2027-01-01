"""Optional sampling controls reach the service without hidden substitutions."""
import json
import unittest
from unittest.mock import patch

import httpx
from openai import BadRequestError, OpenAI

from bootstrap_graph.cli import validate_configuration
from bootstrap_graph.runtime import OpenAIModel


class SamplingTests(unittest.TestCase):
    def test_invalid_configuration_is_rejected_before_client_creation(self):
        for name, invalids in {
            'temperature': [-0.1, 2.01, True, False, '0.2', None, float('nan'), float('inf'), 10**400],
            'top_p': [-0.1, 1.01, True, False, '0.9', None, float('nan'), float('-inf'), 10**400],
        }.items():
            for value in invalids:
                with self.subTest(name=name, value=str(value)), self.assertRaisesRegex(ValueError, name):
                    validate_configuration({name: value})
        with patch('openai.OpenAI') as client:
            with self.assertRaisesRegex(ValueError, 'temperature'):
                OpenAIModel('test', 'dummy', temperature=3)
            client.assert_not_called()

    def test_omitted_controls_stay_omitted_and_explicit_zero_reaches_wire(self):
        for options in ({}, {'temperature': 0}, {'top_p': 0}, {'temperature': 0.2, 'top_p': 0.9},
                        {'temperature': 2, 'top_p': 1}):
            with self.subTest(options=options):
                sent = []
                def handle(request):
                    sent.append(json.loads(request.content))
                    return httpx.Response(200, json={'id': 'r', 'object': 'response', 'created_at': 0,
                        'model': 'test', 'status': 'completed', 'output': []})
                model = OpenAIModel('test', 'dummy', reasoning_effort='medium', **options)
                model.client.close()
                model.client = OpenAI(api_key='dummy', max_retries=0,
                    http_client=httpx.Client(transport=httpx.MockTransport(handle)))
                try:
                    request = model.prepare_request('# fixed', [{'role': 'user', 'content': [{'type':'input_text', 'text':'# seed\n'}]}], [], 128)
                    model.respond_request(request)
                    self.assertEqual(sent, [request])
                    self.assertEqual({k: v for k, v in request.items() if k in ('temperature', 'top_p')}, options)
                    self.assertEqual(request['reasoning'], {'effort': 'medium'})
                finally:
                    model.client.close()

    def test_unsupported_setting_is_not_silently_removed_or_retried(self):
        sent = []
        def handle(request):
            sent.append(json.loads(request.content))
            return httpx.Response(400, json={'error': {'message': 'temperature unsupported',
                'type': 'invalid_request_error', 'param': 'temperature', 'code': 'unsupported_parameter'}})
        model = OpenAIModel('test', 'dummy', temperature=0.2)
        model.client.close()
        model.client = OpenAI(api_key='dummy', max_retries=0,
            http_client=httpx.Client(transport=httpx.MockTransport(handle)))
        try:
            with self.assertRaises(BadRequestError):
                model.respond_request(model.prepare_request('# fixed', [{'role': 'user', 'content': [{'type':'input_text', 'text':'# seed\n'}]}], [], 128))
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]['temperature'], 0.2)
        finally:
            model.client.close()
