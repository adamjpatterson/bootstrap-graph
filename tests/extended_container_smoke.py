"""Opt-in extended-image workflow and worker boundary check; no model or network calls."""
import argparse
import json
from container_helpers import docker

PROGRAM = r'''
import json, os
from pathlib import Path
from bootstrap_graph.executor import Executor
home=Path('/tmp/extended-smoke');home.mkdir(mode=0o755)
(home/'host-private').write_text('private fixture');(home/'host-private').chmod(0o600)
for name in ('work','state'):
 p=home/name;p.mkdir(mode=0o700);os.chown(p,10001,10001)
executor=Executor(home/'work',home/'state',worker_user='bootstrap-worker',timeout=90,output_limit=12000)
command=__COMMAND__
r=executor.call('shell',{'command':command})
assert r['returncode']==0 and not r.get('stdout_truncated'),r
print(r['stdout'])
'''
WORKFLOW = r'''
set -eu
mkdir shadow
printf 'raise RuntimeError("workspace module must not load")\n' > shadow/json.py
PYTHONPATH="$PWD/shadow" bootstrap-worker-info --json --check > inventory.json
python - <<'CHECK'
import csv,io,json,os,subprocess
from pathlib import Path
import bs4,lxml.etree,matplotlib,numpy,openpyxl,pandas,pypdf,requests
assert os.getuid()==10001
assert not any(k in os.environ for k in ('OPENAI_API_KEY','OPENROUTER_API_KEY'))
for p in (Path('/tmp/extended-smoke/host-private'),Path('/proc/1/environ')):
 try:p.read_bytes()
 except PermissionError:pass
 else:raise AssertionError('Worker read protected Host data')
import bootstrap_graph
for p in (Path(bootstrap_graph.__file__),Path(numpy.__file__),Path('/usr/local/bin/bootstrap-worker-info'),Path('/usr/local/bin/node')):
 assert not os.access(p,os.W_OK),str(p)
inventory=json.loads(Path('inventory.json').read_text())
assert inventory['identity']['uid']==10001 and not inventory['missing']
assert 'fixture-secret-never-exposed' not in json.dumps(inventory)
data=pandas.read_csv(io.StringIO('value\n2\n4\n6\n'))
assert numpy.mean(data['value'])==4
Path('result.json').write_text(json.dumps({'mean':float(data['value'].mean())}))
assert bs4.BeautifulSoup('<p>retained finding</p>','html.parser').p.text=='retained finding'
assert lxml.etree.fromstring(b'<value>4</value>').text=='4'
assert requests.Request('GET','https://example.invalid').prepare().method=='GET'
matplotlib.use('Agg');import matplotlib.pyplot as plot
plot.plot(data['value']);plot.savefig('plot.png');assert Path('plot.png').stat().st_size>100
writer=pypdf.PdfWriter();writer.add_blank_page(width=72,height=72)
with open('sample.pdf','wb') as f:writer.write(f)
book=openpyxl.Workbook();book.active['A1']=4;book.save('sample.xlsx')
Path('hello.c').write_text('#include <stdio.h>\nint main(void){puts("compiled");}\n')
print(json.dumps({'profile':inventory['profile'],'uid':os.getuid(),'python_extended_workflow':'passed'}))
CHECK
jq -e '.mean == 4' result.json > /dev/null
rg 'retained' <<'TEXT' > /dev/null
retained finding
TEXT
file plot.png > /dev/null
pdfinfo sample.pdf > /dev/null
pdftotext sample.pdf extracted.txt
node -e 'const fs=require("fs"); if(JSON.parse(fs.readFileSync("result.json")).mean!==4)process.exit(1)'
npm --version > /dev/null
sqlite3 sample.sqlite 'create table observations(value integer); insert into observations values (4);'
gcc hello.c -o hello
./hello | grep -q compiled
pytest --version > /dev/null
'''

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',required=True)
    args=parser.parse_args()
    program=PROGRAM.replace('__COMMAND__',repr(WORKFLOW))
    result=docker('run','--rm','--network','none','--security-opt','no-new-privileges:true',
                  '-e','OPENAI_API_KEY=fixture-secret-never-exposed','--entrypoint',
                  '/opt/bootstrap-graph/venv/bin/python',args.image,'-I','-c',program)
    print(result)
    print('PASS: extended tools, file/data/PDF/plot/JavaScript/C workflow and worker boundary')
