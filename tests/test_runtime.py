"""Graph execution fixtures and protocol-independent limit validation."""
import copy
import json
import tempfile
import unittest
import weakref
import shutil
from pathlib import Path
from bootstrap_graph.runtime import Journal, Limits, OpenAIModel
from bootstrap_graph.execution import Runtime
from execution_fixture import Worker
from execution_fixture import RequestModel, ScriptedModel, response, tool, finish

class MemoryExecutor(Worker):
    def __init__(self):
        directory=tempfile.mkdtemp()
        self._cleanup=weakref.finalize(self,shutil.rmtree,directory,True)
        super().__init__(directory)
    @property
    def shell_calls(self): return len(self.calls)
    @property
    def state(self): return self.call('read_state')

class ExecutionHarness:
    def run_script(self,responses,executor=None,**kwargs):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        from bootstrap_graph.instance import initialize_manifest
        initialize_manifest(home)
        worker=executor or Worker(home)
        journal=Journal(home/'run'); model=ScriptedModel(responses)
        kwargs.setdefault('limits',Limits(max_cycles=16,min_call_interval=0))
        runtime=Runtime(model,worker,'fixed instructions',journal,emit=lambda _:None,
                             instance_home=home,**kwargs)
        result=runtime.run()
        events=[json.loads(line) for line in journal.path.read_text().splitlines()]
        return result,model,events,journal


class LimitTests(unittest.TestCase):
    def test_invalid_limits_rejected(self):
        for name in ('max_cycles','max_calls','max_calls_per_cycle','max_output_tokens','max_input_bytes'):
            for value in (0,-1,True,1.5):
                with self.subTest(name=name,value=value),self.assertRaises(ValueError):
                    Limits(**{name:value}).validate()
        for name in ('min_call_interval','human_timeout'):
            for value in (-1,True,float('nan'),float('inf')):
                with self.subTest(name=name,value=value),self.assertRaises(ValueError):
                    Limits(**{name:value}).validate()
