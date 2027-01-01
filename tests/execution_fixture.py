"""Scripted Responses API fixtures for tools."""
import copy
import json
import itertools
import tempfile
import weakref
import shutil
from pathlib import Path

from bootstrap_graph.runtime import OpenAIModel
from bootstrap_graph.worker import state_action, save_state

LABELS = itertools.count(1)

SEED = '''@prefix q: <urn:bootstrap:> .
q:Process q:entryPoint q:Orient .
q:Orient a q:Operation ; q:procedure "Inspect." .
'''


def frame(action='stop', body=''):
    return tool(action, {'message':body})


def message(text):
    return {'type':'message', 'role':'assistant', 'status':'completed',
            'content':[{'type':'output_text', 'text':text}]}


def response(*output, status='completed'):
    return {'status':status, 'output':list(output), 'usage':{'total_tokens':17}}


def finish(continue_running=True):
    return tool('consolidate' if continue_running else 'stop', {})


def tool(name, args, identifier=None):
    identifier = identifier or 'c'+str(next(LABELS))
    if name in ('stop','wait','consolidate'):
        return dict(type='function_call',name=name,arguments='{}',call_id=identifier)
    return dict(type='custom_tool_call',name=name,call_id=identifier,
                input=args.get('command',args.get('message',args.get('question',''))))


def request_source(request):
    return ''.join(item.get('output','') + ''.join(block['text'] for block in item.get('content',[]))
                   for item in request['input'][1:])


def request_instructions(request):
    return ''.join(block['text'] for block in request['input'][0]['content'])


class RequestModel:
    base_url='https://api.openai.com/v1'
    model='test-model'
    reasoning_effort=None
    prepare_request=OpenAIModel.prepare_request
    def respond_request(self,request):
        return self.respond(request_instructions(request),[dict(role=item.get('role','tool'),
            content=item.get('output','')+''.join(block['text'] for block in item.get('content',[]))) for item in request['input'][1:]],
            request['tools'],request['max_output_tokens'])


class ScriptedModel(RequestModel):
    def __init__(self,responses):
        self.responses=iter(responses)
        self.requests=[]
    def respond(self,instructions,messages,tools,max_output_tokens):
        self.requests.append(copy.deepcopy(messages))
        result=next(self.responses)
        if isinstance(result,Exception):raise result
        return result


class Model(RequestModel):
    """Tool call fixture which records complete prepared API requests."""
    def __init__(self,outputs):self.outputs=iter(outputs);self.requests=[]
    def respond_request(self,request):
        self.requests.append(copy.deepcopy(request))
        value=next(self.outputs)
        if callable(value):return value(request)
        if isinstance(value,Exception):raise value
        return response(value)


class Worker:
    worker_user=None
    """Real revision storage with a deterministic shell substitute."""
    def __init__(self,root):
        self.state_dir=Path(root)/'state';self.state_dir.mkdir()
        self.workspace=Path(root)/'work';self.workspace.mkdir()
        self.calls=[];self.failure=None
        save_state(self.state_dir,SEED,None,'initial')
    def call(self,action,arguments=None):
        if action=='shell':
            self.calls.append(arguments)
            if self.failure:raise self.failure
            return {'returncode':0,'stdout':'exact result\n','stderr':'','timed_out':False}
        return state_action({'action':action,'arguments':arguments or {},'state_dir':str(self.state_dir)})


class MemoryExecutor(Worker):
    def __init__(self):
        directory=tempfile.mkdtemp()
        self._cleanup=weakref.finalize(self,shutil.rmtree,directory,True)
        super().__init__(directory)
    @property
    def shell_calls(self):return len(self.calls)
    @property
    def state(self):return self.call('read_state')
