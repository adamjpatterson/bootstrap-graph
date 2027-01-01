"""Exercise interrupted journal publication with a real unprivileged container worker."""
import argparse
import subprocess

CHECK = r'''
import contextlib, copy, io, json
from pathlib import Path
from bootstrap_graph.cli import main
from bootstrap_graph.execution import Runtime
from bootstrap_graph.executor import Executor
from bootstrap_graph.records import summarize
from bootstrap_graph.runtime import Journal, Limits, OpenAIModel

home = Path('/srv/bootstrap-graph/instances/recovery-trial')
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert main(['init', '--home', str(home), '--worker-user', 'bootstrap-worker']) == 0
worker = Executor(home/'work', home/'state', worker_user='bootstrap-worker')
worker.call('initialize', graph_text=(home/'initial-graph.ttl').read_text(),
            base_iri=(home/'work').as_uri()+'/')

def call(name, body='', identity='call'):
    if name == 'stop':
        return dict(type='function_call', name=name, call_id=identity, arguments='{}')
    return dict(type='custom_tool_call', name=name, call_id=identity, input=body)

class Model:
    model='fixture'
    reasoning_effort=None
    base_url='https://example.invalid/v1'
    prepare_request=OpenAIModel.prepare_request
    def __init__(self, output):
        self.output=output
        self.requests=[]
    def respond_request(self, request):
        self.requests.append(copy.deepcopy(request))
        assert len(self.requests) == 1
        return dict(status='completed', output=self.output)

def runtime(index, model, fault=None):
    journal=Journal(home/'records'/str(index))
    journal.start(home)
    journal.event('configuration', local=False)
    return Runtime(model, worker, 'Fixture instructions', journal,
                   Limits(max_calls=4), instance_home=home, emit=lambda _:None, fault=fault)

class Crash(BaseException):
    pass

def fault(stage):
    if stage == 'journal_event_saved':
        raise Crash()

message=dict(type='message', role='assistant', status='completed',
             content=[dict(type='output_text', text='q:RecoveryTrial q:checked true .')])
first=runtime(1, Model([message,call('shell',
    'test "$(id -u)" = 10001 || exit 99; printf once >> marker; exit 7')]), fault)
try:
    first.run()
except Crash:
    pass
else:
    raise AssertionError('Interruption was not reached')
saved=json.loads(first.path.read_text())
assert saved['pending'] is None and saved['outbox']

second=runtime(2, Model([call('stop',identity='stop-two')]))
assert second.run()['status'] == 'stopped'
third=runtime(3, Model([call('stop',identity='stop-three')]))
assert third.run()['status'] == 'stopped'
assert (home/'work/marker').read_text() == 'once'
rows=[json.loads(line) for line in first.journal.path.read_text().splitlines()]
results=[row for row in rows if row['event'] == 'tool_result']
assert len(results) == 1 and results[0]['result']['result']['returncode'] == 7
assert sum(row['event'] == 'exchange_commit' for row in rows) == 1
assert summarize({'path':str(first.journal.directory)})['failures']['counts']['command_failures'] == 1
assert json.loads(first.path.read_text())['outbox'] is None
assert 'q:RecoveryTrial' in worker.call('read_state')['graph']
print('PASS: real worker action executed once; interrupted results reconciled once with correct failure counts')
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    args = parser.parse_args()
    result = subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'none',
                             '--entrypoint', '/opt/bootstrap-graph/venv/bin/python', args.image,
                             '-I', '-B', '-'], input=CHECK, text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise SystemExit(result.stderr or result.stdout or 'Container recovery diagnostic failed')
    print(result.stdout, end='')
