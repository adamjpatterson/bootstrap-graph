"""Opt-in tool integration diagnostic using the shared HTTP/GUI workflow."""
import argparse
from container_workflow import run
from container_helpers import WORKER_CHECK, MARKER

PROVIDER = r'''
import json,uuid
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from rdflib import Graph,Namespace
Q=Namespace('urn:bootstrap:');CHECK=__CHECK__;MARKER=__MARKER__;OPTIONS=__OPTIONS__
def call(name,body='',identifier=None):
 identifier=identifier or uuid.uuid4().hex
 if name in ('stop','consolidate'):return dict(type='function_call',name=name,arguments='{}',call_id=identifier,status='completed')
 return dict(type='custom_tool_call',name=name,input=body,call_id=identifier,status='completed')
def public(text):return dict(type='message',role='assistant',phase='commentary',status='completed',content=[dict(type='output_text',text=text,annotations=[])])
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def do_POST(self):
  req=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
  assert {x['name'] for x in req['tools']}=={'shell','edit_graph','send_message','request_message','consolidate','stop','wait'}
  assert req['parallel_tool_calls'] is False
  texts=[x for x in req['input'][1:] if x.get('role')]
  def text(x):return ''.join(p['text'] for p in x['content'])
  def bare(x):return '\n'.join(line for line in text(x).splitlines() if not line.startswith('# Authorship:')).strip()
  source='\n'.join(bare(x) for x in texts if bare(x).startswith(('@','q:')))
  graph=Graph().parse(data=source,format='turtle')
  calls=[x for x in req['input'] if x.get('type') in ('custom_tool_call','function_call')]
  names=[x['name'] for x in calls]
  if graph.value(Q.Trial,Q.saved) and OPTIONS['consolidation_roles']=='preserve' and OPTIONS['message_layout']!='document':
   expected='assistant' if OPTIONS['message_layout']=='assistant_user' else 'user'
   authored=[x for x in texts if 'q:saved' in text(x)]
   assert authored and all(x['role']==expected for x in authored),'Retained role changed'
  if not graph.value(Q.Trial,Q.started):
   output=[public('q:Trial q:started true ; q:artifact <counter.txt> .'),call('shell',"python - <<'CHECK'\n"+CHECK+'\nCHECK\n')]
  elif not graph.value(Q.Trial,Q.saved) and 'request_message' not in names:
   result=next(x for x in req['input'] if x.get('type')=='custom_tool_call_output')
   assert 'passed' in json.loads(result['output'])['result']['stdout']
   assert str(graph.value(Q.Trial,Q.artifact))=='file:///srv/bootstrap-graph/instances/trial/work/counter.txt'
   output=[call('request_message','Which marker should I save?')]
  elif not graph.value(Q.Trial,Q.saved):
   assert MARKER in json.dumps(req['input'])
   output=[public('q:Trial q:saved '+json.dumps(MARKER)+' .'),call('consolidate')]
  elif 'send_message' not in names:
   assert not calls,'Completed tool history survived consolidation'
   assert any('Human input carried by Turtle.' in text(x) for x in texts),'Active input lost'
   output=[call('send_message','Saved: '+MARKER+'\n')]
  else:output=[call('stop')]
  value=dict(id='resp_'+uuid.uuid4().hex,object='response',created_at=0,status='completed',model='container-fixture',output=output,usage=dict(input_tokens=0,output_tokens=0,total_tokens=0))
  body=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
ThreadingHTTPServer(('0.0.0.0',9000),Handler).serve_forever()
'''.replace('__CHECK__',repr(WORKER_CHECK)).replace('__MARKER__',repr(MARKER))

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--image',required=True);parser.add_argument('--browser',action='store_true');parser.add_argument('--screenshot')
 parser.add_argument('--message-layout',default='assistant_user');parser.add_argument('--authorship-labels',default='none');parser.add_argument('--consolidation-roles',default='preserve');parser.add_argument('--external-input-role',default='mapped');parser.add_argument('--role-mapping-explanation',default='none')
 a=parser.parse_args()
 run(a.image,a.browser,a.screenshot,a.message_layout,a.authorship_labels,a.consolidation_roles,a.external_input_role,a.role_mapping_explanation,provider_source=PROVIDER)
