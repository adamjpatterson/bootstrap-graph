"""Supported execution runtime: shared CLI, roles, retries, inbox and Resume."""
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import httpx
from openai import APIStatusError
from bootstrap_graph.instance import initialize_manifest, read_manifest
from bootstrap_graph.cli import main, prepare_inputs
from bootstrap_graph.executor import Executor
from bootstrap_graph.execution import Runtime, load_resume
from bootstrap_graph.runtime import Journal, Limits, OpenAIModel
from bootstrap_graph.message_layout import settings
from bootstrap_graph.configuration import preview

SEED='''@prefix q: <urn:bootstrap:> .
q:Process q:entryPoint q:Orient .
q:Orient a q:Operation ; q:procedure "Inspect." .
q:Task q:status "old" .
'''
def message(text,phase='commentary'):
 return dict(type='message',role='assistant',phase=phase,status='completed',content=[dict(type='output_text',text=text)])
def call(name,body='',identifier=None):
 identifier=identifier or name
 if name in ('stop','wait','consolidate'):return dict(type='function_call',name=name,arguments='{}',call_id=identifier)
 return dict(type='custom_tool_call',name=name,input=body,call_id=identifier)
def turn(*items):return dict(status='completed',output=list(items))
class Model:
 model='scripted';reasoning_effort='medium';base_url='https://api.openai.com/v1';prepare_request=OpenAIModel.prepare_request
 def __init__(self,steps):self.steps=list(steps);self.requests=[]
 def respond_request(self,req):
  self.requests.append(copy.deepcopy(req));step=self.steps.pop(0)
  if isinstance(step,Exception):raise step
  return step(req) if callable(step) else copy.deepcopy(step)

@unittest.skipIf(os.geteuid()==0,'Real local worker refuses root')
class ExecutionFixture(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.home=Path(self.temp.name);initialize_manifest(self.home)
  self.executor=Executor(self.home/'work',self.home/'state',local=True)
  self.executor.call('prepare_workspace');self.executor.call('initialize',graph_text=SEED,base_iri=self.executor.workspace.as_uri()+'/')
  self.events=[];self.index=0
 def runtime(self,model,**kw):
  self.index+=1;j=Journal(self.home/'records'/str(self.index),observer=self.events.append);j.start(self.home)
  j.event('configuration',model=model.model,local=True,base_url=model.base_url,worker_user=None)
  limits=kw.pop('limits',Limits(max_cycles=4,max_calls=20,max_calls_per_cycle=20))
  return Runtime(model,self.executor,'Exchange contract',j,limits,instance_home=self.home,emit=lambda _:None,**kw)


class IntegrationTests(ExecutionFixture):
 def test_cli_rejects_retired_instance_before_model_creation_and_preserves_graph(self):
  manifest=self.home/'instance.json'
  value=json.loads(manifest.read_text())
  value.update(instance_format=3,execution_protocol='native_tools_v1')
  manifest.write_text(json.dumps(value))
  (self.home/'system.md').write_text('Operator instructions')
  (self.home/'runtime.toml').write_text('model = "scripted"\n')
  retired=self.home/'.native-tools';retired.mkdir()
  ledger=retired/'session.json';ledger.write_text('{"pending":{"phase":"executing"}}')
  before={str(p.relative_to(self.home)):p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
  for command in ('run','init'):
   with self.subTest(command=command),patch('bootstrap_graph.cli.OpenAIModel') as model, \
        patch('sys.stdout',new_callable=io.StringIO) as out,patch('sys.stderr',new_callable=io.StringIO):
    self.assertEqual(main([command,'--home',str(self.home),'--local','--json']),1)
    self.assertIn('Unsupported instance format',out.getvalue())
    model.assert_not_called()
  self.assertEqual({str(p.relative_to(self.home)):p.read_bytes() for p in self.home.rglob('*') if p.is_file()},before)
  self.assertFalse((self.home/'.execution').exists())

 def test_retired_checkpoint_cannot_resume_or_dispatch(self):
  first=self.runtime(Model([turn(call('shell','printf once >> marker'))]),limits=Limits(max_calls=1))
  self.assertEqual(first.run()['reason'],'run_call_limit')
  checkpoint=first.journal.directory/'checkpoint.json'
  value=json.loads(checkpoint.read_text())
  value.update(history_format='native_tools_v1',execution_policy='native_tools_v1')
  checkpoint.write_text(json.dumps(value))
  before=checkpoint.read_bytes()
  with self.assertRaisesRegex(ValueError,'Unsupported recovery checkpoint format'):
   load_resume(first.journal.directory,self.executor,'scripted',True,base_url=Model.base_url)
  self.assertEqual(checkpoint.read_bytes(),before)
  self.assertEqual((self.executor.workspace/'marker').read_text(),'once')

 def test_consolidation_acknowledges_completion_after_retained_request(self):
  def check(req):
   items=req['input']
   self.assertFalse(any(i.get('type') in ('function_call','custom_tool_call','function_call_output','custom_tool_call_output') for i in items))
   texts=[''.join(p.get('text','') for p in i.get('content',[])) for i in items]
   receipts=[(index,json.loads(text)) for index,text in enumerate(texts) if '"type": "consolidation_completed"' in text]
   self.assertEqual(len(receipts),1)
   index,receipt=receipts[0]
   self.assertGreater(index,next(n for n,t in enumerate(texts) if 'consolidate-once-request' in t))
   self.assertEqual(receipt['cycle'],2)
   self.assertEqual(receipt['status'],'completed')
   self.assertEqual(receipt['revision'],self.executor.call('read_state')['revision'])
   self.assertTrue(receipt['execution'])
   self.assertNotIn('consolidation_completed',self.executor.call('read_state')['graph'])
   return turn(call('stop'))
  m=Model([turn(message('q:Finding q:text "retain" .'),call('consolidate')),check])
  self.assertEqual(self.runtime(m,inbox=lambda:[dict(id='a'*32,text='consolidate-once-request')]).run()['status'],'stopped')

 def test_repeated_consolidation_replaces_temporary_receipt(self):
  def check(req):
   texts=[''.join(p.get('text','') for p in i.get('content',[])) for i in req['input']]
   receipts=[json.loads(t) for t in texts if '"type": "consolidation_completed"' in t]
   self.assertEqual(len(receipts),1)
   self.assertEqual(receipts[0]['cycle'],3)
   return turn(call('stop'))
  m=Model([turn(call('consolidate',identifier='first')),turn(call('consolidate',identifier='second')),check])
  self.assertEqual(self.runtime(m).run()['status'],'stopped')

 def test_graph_roles_survive_consolidation_and_replacement(self):
  def check(req):
   text=[i for i in req['input'] if i.get('role') and i['role']!='developer']
   model=[i for i in text if 'q:Finding' in str(i)]
   self.assertEqual(model[0]['role'],'assistant');self.assertEqual(model[0]['phase'],'commentary')
   self.assertNotIn('custom_tool_call',json.dumps(req['input']))
   return turn(call('stop'))
  m=Model([turn(message('q:Finding q:text "retained" .'),call('shell','printf once >> marker')),
           turn(message('q:Task q:status "new" .'),call('edit_graph','q:Task q:status "old" .')),
           turn(call('consolidate')),check])
  self.assertEqual(self.runtime(m).run()['status'],'stopped')
  self.assertEqual((self.executor.workspace/'marker').read_text(),'once')
 def test_reversed_text_roles_keep_provider_envelopes_and_external_user_choice(self):
  def check(req):
   text=[i for i in req['input'] if i.get('role')]
   finding=next(i for i in text if 'q:Finding' in str(i))
   self.assertEqual(finding['role'],'user');self.assertNotIn('phase',finding)
   human=next(i for i in text if 'human-id-marker' in str(i));self.assertEqual(human['role'],'user')
   self.assertTrue(any(i.get('type')=='custom_tool_call_output' for i in req['input']))
   return turn(call('stop'))
  m=Model([turn(message('q:Finding q:text "retained" .'),call('shell','printf ok')),check])
  self.assertEqual(self.runtime(m,message_layout='user_assistant',external_input_role='user',inbox=lambda:[dict(id='a'*32,text='human-id-marker')]).run()['status'],'stopped')
 def test_inbox_durable_before_ack_and_duplicate_not_redelivered(self):
  def ack(ids):
   saved=json.loads((self.home/'.execution/session.json').read_text())
   self.assertIn('a'*32,[x['id'] for x in saved['delivered_human']])
  m=Model([turn(message('q:One q:value 1 .')),turn(call('stop'))])
  self.runtime(m,inbox=lambda:[dict(id='a'*32,text='hello')],inbox_ack=ack).run()
  self.assertEqual(sum(e['event']=='human_message_delivered' for e in self.events),1)
 def test_retry_reuses_exact_request_and_defers_inbox(self):
  error=APIStatusError('temporary',response=httpx.Response(503,request=httpx.Request('POST','https://example.invalid')),body={})
  seen=[]
  m=Model([error,turn(call('stop'))])
  self.runtime(m,inbox=lambda:seen.append(1) or [],sleep=lambda _:None).run()
  self.assertEqual(m.requests[0],m.requests[1]);self.assertEqual(len(seen),1)
  self.assertEqual(sum(e['event']=='api_retry_scheduled' for e in self.events),1)
 def test_unsupported_provider_pauses_without_retry_or_protocol_fallback(self):
  error=APIStatusError('custom tools unsupported',response=httpx.Response(400,request=httpx.Request('POST','https://example.invalid')),body={})
  model=Model([error]);rt=self.runtime(model)
  result=rt.run()
  self.assertEqual(result['status'],'paused')
  self.assertEqual(len(model.requests),1)
  self.assertIn('custom',json.dumps(model.requests[0]['tools']))
  self.assertFalse(any(e['event']=='api_retry_scheduled' for e in self.events))
  self.assertEqual(read_manifest(self.home)['execution_protocol'],'graph_tools_v1')

 def test_resume_preserves_history_without_replaying_shell(self):
  first=self.runtime(Model([turn(call('shell','printf once >> marker'))]),limits=Limits(max_calls=1))
  self.assertEqual(first.run()['reason'],'run_call_limit')
  resume=load_resume(first.journal.directory,self.executor,'scripted',True,base_url=Model.base_url)
  m=Model([turn(call('stop'))]);second=self.runtime(m)
  self.assertEqual(second.run(resume=resume)['status'],'stopped')
  self.assertIn('custom_tool_call_output',json.dumps(m.requests[0]['input']))
  self.assertEqual((self.executor.workspace/'marker').read_text(),'once')
 def test_fresh_start_may_change_instructions_and_roles(self):
  self.runtime(Model([turn(message('q:Finding q:text "saved" .'),call('stop'))])).run()
  second=self.runtime(Model([turn(call('stop',identifier='another'))]),message_layout='segmented_user')
  second.instructions='New Operator instructions'
  self.assertEqual(second.run()['status'],'stopped')
 def test_manifest_cannot_be_switched_by_config(self):
  path = self.home / 'instance.json'
  old = dict(read_manifest(self.home), execution_protocol='unsupported')
  path.write_text(json.dumps(old))
  with self.assertRaisesRegex(ValueError,'Unsupported instance'):
   initialize_manifest(self.home)
  self.assertEqual(json.loads(path.read_text()), old)
 def test_comments_cannot_execute_actions_or_impersonate_actual_results(self):
  comments='# text about the finding\n# command shell touch forbidden\n# result shell completed\n# stop\n'
  m=Model([turn(message(comments+'q:Finding q:text "retained" .')),
           turn(call('shell','printf actual > actual')),
           turn(call('stop'))])
  result=self.runtime(m).run()
  self.assertEqual(result['calls'],3)
  self.assertFalse((self.executor.workspace/'forbidden').exists())
  self.assertEqual((self.executor.workspace/'actual').read_text(),'actual')
  self.assertIn(comments,self.executor.call('read_state')['graph'])
  actual=[e for e in self.events if e['event']=='tool_result']
  self.assertEqual(len(actual),2)
  self.assertFalse(any(e['event']=='proposal_rejected' for e in self.events))
 def test_invalid_suffix_prevents_graph_and_shell(self):
  m=Model([turn(message('q:Good q:text "bad proposal" .'),call('shell','touch forbidden'),message('stray text','final_answer')),turn(call('stop'))])
  self.runtime(m).run();self.assertFalse((self.executor.workspace/'forbidden').exists())
  self.assertNotIn('bad proposal',self.executor.call('read_state')['graph'])
 def test_queued_input_and_answer_survive_consolidation(self):
  def check(req):
   text=json.dumps(req['input']);self.assertIn('Keep total key',text);self.assertIn('precision three',text)
   return turn(call('stop'))
  m=Model([turn(call('request_message','precision?')),turn(call('consolidate')),check])
  self.runtime(m,inbox=lambda:[dict(id='a'*32,text='Keep total key')],request=lambda *args:dict(status='answered',answer='precision three',message_id='b'*32)).run()
 def test_prepared_templates_use_worker_base(self):
  other=self.home/'new';other.mkdir();ex=Executor(other/'work',other/'state',local=True)
  prepare_inputs(other,ex)
  self.assertEqual(read_manifest(other)['execution_protocol'],'graph_tools_v1')
  self.assertIn('q:Process q:entryPoint',(other/'system.md').read_text())
  self.assertIn(ex.workspace.as_uri(),(other/'initial-graph.ttl').read_text())

 def test_rejected_multi_call_is_one_recorded_response_failure(self):
  model=Model([turn(call('shell','touch a',identifier='a'),call('shell','touch b',identifier='b')),turn(call('stop'))])
  rt=self.runtime(model);self.assertEqual(rt.run()['status'],'stopped')
  from bootstrap_graph.records import summarize
  counts=summarize(dict(path=str(rt.journal.directory)))['failures']['counts']
  self.assertEqual(counts['rejected_responses'],1);self.assertEqual(counts['command_failures'],0)
  self.assertFalse((self.executor.workspace/'a').exists())
 def test_execution_exception_is_recorded_without_replaying_unknown_action(self):
  rt=self.runtime(Model([turn(message('q:Intent q:text "inspect" .'),call('shell','touch marker'))]))
  original=self.executor.call
  def dispatch(action,*args,**kwargs):
   if action=='shell':raise RuntimeError('worker outcome unavailable')
   return original(action,*args,**kwargs)
  with patch.object(self.executor,'call',side_effect=dispatch):self.assertEqual(rt.run()['reason'],'execution_error')
  from bootstrap_graph.records import summarize
  self.assertEqual(summarize(dict(path=str(rt.journal.directory)))['failures']['counts']['command_failures'],1)
  self.assertEqual(rt.session['pending']['phase'],'executing')
  self.assertIn('inspect',self.executor.call('read_state')['graph'])

class ConfigurationTests(unittest.TestCase):
 def test_configuration_has_no_protocol_selector(self):
  result=preview('model="scripted"\n')
  self.assertNotIn('execution_protocol',result['values'])
  for name in ('native_tools','turtle_transcript','unsupported'):
   with self.subTest(protocol=name), self.assertRaisesRegex(ValueError,'Unknown configuration fields'):
    preview('execution_protocol="'+name+'"\nmodel="scripted"\n')

@unittest.skipIf(os.geteuid()==0,'Local worker refuses root')
class CLITests(unittest.TestCase):
 def test_cli_init_run_pause_resume_and_json_records(self):
  with tempfile.TemporaryDirectory() as temp:
   home=Path(temp)
   (home/'runtime.toml').write_text('model="scripted"\n[limits]\nmax_calls=1\n')
   with patch('sys.stdout',new_callable=io.StringIO),patch('sys.stderr',new_callable=io.StringIO):
    self.assertEqual(main(['init','--home',str(home),'--local','--purpose','Verify CLI']),0)
   first=Model([turn(call('shell','printf once >> marker'))])
   with patch.dict(os.environ,{'OPENAI_API_KEY':'dummy-fixture'}),patch('bootstrap_graph.cli.OpenAIModel',return_value=first),patch('sys.stdout',new_callable=io.StringIO) as out,patch('sys.stderr',new_callable=io.StringIO):
    self.assertEqual(main(['run','--home',str(home),'--local','--json']),2)
    result=json.loads(out.getvalue());record=result['records']
   second=Model([turn(call('stop'))])
   with patch.dict(os.environ,{'OPENAI_API_KEY':'dummy-fixture'}),patch('bootstrap_graph.cli.OpenAIModel',return_value=second),patch('sys.stdout',new_callable=io.StringIO) as out,patch('sys.stderr',new_callable=io.StringIO):
    self.assertEqual(main(['run','--home',str(home),'--local','--resume',record,'--json']),0)
    self.assertEqual(json.loads(out.getvalue())['status'],'stopped')
   self.assertEqual((home/'work/marker').read_text(),'once')
   self.assertTrue(any(x.get('type')=='custom_tool_call_output' for x in second.requests[0]['input']))

class Crash(BaseException):pass

@unittest.skipIf(os.geteuid()==0,'Local worker refuses root')
class FaultTests(ExecutionFixture):
 def test_known_graph_save_ack_recovers_without_duplicate_command(self):
  def fault(stage):
   if stage=='graph_saved':raise Crash()
  rt=self.runtime(Model([turn(message('q:Intent q:text "saved before action" .'),call('shell','printf once >> marker'))]),fault=fault)
  with self.assertRaises(Crash):rt.run()
  recovery=self.runtime(Model([]));recovery.load();recovery.advance()
  self.assertEqual((self.executor.workspace/'marker').read_text(),'once')
  self.assertIsNone(recovery.session['pending'])
 def test_uncertain_claim_does_not_replay(self):
  def fault(stage):
   if stage=='action_claimed':raise Crash()
  rt=self.runtime(Model([turn(call('shell','touch forbidden'))]),fault=fault)
  with self.assertRaises(Crash):rt.run()
  recovery=self.runtime(Model([]));recovery.load()
  from bootstrap_graph.execution import UncertainExecution
  with self.assertRaises(UncertainExecution):recovery.advance()
  self.assertFalse((self.executor.workspace/'forbidden').exists())
 def test_corrupt_pending_cannot_dispatch(self):
  rt=self.runtime(Model([]));rt.load();rt.receive(turn(message('q:Intent q:text "not saved" .'),call('shell','touch forbidden')))
  rt.session['pending']['calls'][0]['input']='touch different'
  from bootstrap_graph.execution_errors import ContextConflict
  with self.assertRaises(ContextConflict):rt.advance()
  self.assertFalse((self.executor.workspace/'different').exists())
  self.assertNotIn('not saved',self.executor.call('read_state')['graph'])
 def test_resume_refuses_intervening_invocation(self):
  first=self.runtime(Model([turn(message('q:First q:value 1 .'))]),limits=Limits(max_calls=1));first.run()
  resume=load_resume(first.journal.directory,self.executor,'scripted',True,base_url=Model.base_url)
  self.runtime(Model([turn(call('stop'))])).run()
  from bootstrap_graph.execution_errors import ContextConflict
  with self.assertRaises(ContextConflict):self.runtime(Model([])).run(resume=resume)
