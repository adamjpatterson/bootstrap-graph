"""Exercise starting-input editors on a temporary local Host; no model calls.

Requires Playwright and Chromium. Run with the development Python environment.
"""
from pathlib import Path
import subprocess,tempfile,json,time,os,sys
from urllib.request import Request,urlopen
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
os.umask(0o077)
fixture=tempfile.TemporaryDirectory(prefix='bootstrap-inputs-browser-');folder=Path(fixture.name);home=folder/'example';home.mkdir()
log=(folder/'server.log').open('w')
p=subprocess.Popen([sys.executable,'-m','bootstrap_graph','--serve','--local','--home',str(home),'--browse-root',str(folder),'--json'],cwd=root,stdout=log,stderr=log)
try:
 for _ in range(100):
  lines=(folder/'server.log').read_text().splitlines()
  started=[json.loads(l) for l in lines if l.startswith('{') and 'server_started' in l]
  if started:break
  time.sleep(.1)
 else:raise RuntimeError('Test server did not start')
 url=started[-1]['url']
 with sync_playwright() as browser:
  b=browser.chromium.launch(headless=True);page=b.new_page(bypass_csp=True,viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  page.goto(url);page.get_by_role('button',name='Configuration',exact=True).click();page.locator('#starting-inputs-heading').wait_for()
  page.wait_for_function("document.getElementById('input-system').value.length > 0")
  assert page.locator('#input-system').input_value().startswith('#')
  page.locator('#starting-inputs details').nth(0).locator('summary').click();page.locator('#purpose').fill('Study a controlled fixture.')
  page.get_by_role('button',name='Validate inputs',exact=True).click();page.wait_for_function("document.getElementById('input-graph').value.includes('Study a controlled fixture.')")
  page.locator('#starting-inputs details').nth(3).locator('summary').click()
  page.locator('#input-graph').fill('bad turtle!')
  with page.expect_response(lambda r: r.request.method=='POST' and r.url.endswith('/api/inputs/save')) as saved:
   page.get_by_role('button',name='Save draft',exact=True).click()
  assert saved.value.status==200 and not saved.value.json()['valid']
  assert (home/'.inputs/draft.json').exists()
  page.reload();page.get_by_role('button',name='Configuration',exact=True).click();page.wait_for_function("document.getElementById('input-graph').value==='bad turtle!'")
  page.on('dialog',lambda dialog:dialog.accept())
  with page.expect_response(lambda r: r.request.method=='POST' and r.url.endswith('/api/inputs/reset')) as reset:
   page.get_by_role('button',name='Load defaults',exact=True).click()
  assert reset.value.status==200
  page.wait_for_function("document.getElementById('input-graph').value.includes('q:Process')")
  with page.expect_response(lambda r: r.request.method=='POST' and r.url.endswith('/api/inputs/initialize')) as initialized:
   page.get_by_role('button',name='Initialize instance',exact=True).click()
  assert initialized.value.status==200,initialized.value.json()
  page.locator('#apply-inputs').wait_for(state='visible')
  assert (home/'initial-graph.ttl').exists()
  assert page.locator('#purpose').get_attribute('readonly') is not None
  page.locator('#starting-inputs details').nth(1).locator('summary').click();page.locator('#input-system').fill('# Reviewed operator instructions\nUse the graph.')
  with page.expect_response(lambda response: response.request.method=='POST' and response.url.endswith('/api/inputs/apply')) as applied:
   page.get_by_role('button',name='Apply instructions for next Start',exact=True).click()
  assert applied.value.status==200
  page.get_by_role('button',name='Create new instance from these inputs',exact=True).click();page.locator('#clone-inputs-dialog').wait_for(state='visible');page.locator('#clone-target').fill(str(home));page.locator('#clone-inputs-form').get_by_role('button',name='Create instance',exact=True).click();page.locator('#clone-inputs-error').get_by_text('File exists',exact=False).wait_for();page.locator('#clone-target').fill(str(folder/'copied'));page.locator('#clone-inputs-form').get_by_role('button',name='Create instance',exact=True).click();page.wait_for_function("!document.getElementById('clone-inputs-dialog').open")
  assert (folder/'copied/.inputs/draft.json').exists()
  page.locator('#input-system').fill('# Unsaved edits bound to the original instance.')
  def remote_select(path):
   request=Request(started[-1]['api_url']+'select',data=json.dumps({'home':str(path)}).encode(),headers={'X-Bootstrap-Token':started[-1]['token'],'Content-Type':'application/json'})
   with urlopen(request) as result:assert result.status==200
  remote_select(folder/'copied');page.wait_for_function("document.getElementById('instance-title').textContent==='copied'")
  remote_select(home);page.wait_for_function("document.getElementById('input-system').value==='# Unsaved edits bound to the original instance.'")
  page.locator('#starting-inputs details').nth(3).locator('summary').click();page.get_by_role('button',name='Preview graph',exact=True).click();page.locator('#input-graph-preview').wait_for(state='visible')
  page.set_viewport_size({'width':800,'height':900});assert page.locator('#config').is_visible()
  assert not errors,errors
  b.close();print(json.dumps({'browser_workflow':'passed','browser_errors':errors}))
finally:
 p.terminate();p.wait(timeout=10);log.close();fixture.cleanup()
