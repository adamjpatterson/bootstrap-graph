"""Opt-in integrated tool diagnostic; isolated Docker, scripted API."""
import json
from urllib.parse import quote
from urllib.request import Request, urlopen
import uuid

from container_helpers import docker, connection, wait_for, PYTHON, HOME, MARKER, WORKER_CHECK


def run(image, browser=False, screenshot=None, message_layout='assistant_user', authorship_labels='none',
        consolidation_roles='preserve', external_input_role='mapped', role_mapping_explanation='none',
        *, provider_source):
    options=dict(message_layout=message_layout,authorship_labels=authorship_labels,
                 consolidation_roles=consolidation_roles,external_input_role=external_input_role,
                 role_mapping_explanation=role_mapping_explanation)
    name = 'bootstrap-execution-smoke-'+uuid.uuid4().hex[:10]
    host, provider, volume = name+'-host', name+'-provider', name+'-volume'
    docker('network', 'create', name)
    try:
        docker('volume', 'create', volume)
        docker('run', '-d', '--name', provider, '--network', name, '--network-alias', 'provider',
               '--entrypoint', PYTHON, image, '-I', '-u', '-c', provider_source.replace('__OPTIONS__',repr(options)))
        docker('run', '-d', '--name', host, '--network', name, '-p', '127.0.0.1::8080',
               '--mount', f'type=volume,source={volume},target=/srv/bootstrap-graph',
               '--security-opt', 'no-new-privileges:true', '-e', 'OPENAI_API_KEY=dummy-test',
               '-e', 'NO_PROXY=provider', image)
        url, token = connection(host)

        def api(route, body=None):
            headers = {'X-Bootstrap-Token': token, 'X-Bootstrap-Instance': quote(HOME, safe='')}
            data = None
            if body is not None:
                headers['Content-Type'] = 'application/json'
                data = json.dumps(body).encode()
            with urlopen(Request(url+'api/'+route, data=data, headers=headers), timeout=15) as stream:
                return json.load(stream)

        api('create', {'parent': '/srv/bootstrap-graph/instances', 'name': 'trial'})
        config = api('config')
        draft = api('config/preview', {'text': config['draft_text'], 'values': {
            'model': 'container-fixture',
            'base_url': 'http://provider:9000/v1', 'reasoning_effort': None,
            **options,
            'limits.min_call_interval': 0, 'limits.max_calls': 2, 'limits.max_cycles': 8}})['text']
        api('init', {'text': draft, 'digest': config['digest'], 'purpose': 'Test tool integration.'})
        assert api('config')['ready']
        api('message', {'text': 'Human input carried by Turtle.'})
        api('start', {})
        pending = wait_for(lambda: api('status')['pending'])
        api('answer', {'id': pending['id'], 'text': MARKER})
        wait_for(lambda: not api('status')['active'])
        assert api('status')['result']['reason'] == 'run_call_limit'
        paused = api('records')[0]
        assert paused['resumable'] and paused['execution_policy'] == 'graph_tools_v1'
        # Restart the server too, so this checks durable continuation rather than memory.
        docker('stop', '--time', '120', host)
        docker('start', host)
        url, token = connection(host, previous_token=token)
        api('select', {'home': HOME})
        api('start', {'resume': paused['path']})
        wait_for(lambda: not api('status')['active'])
        assert api('status')['result']['reason'] == 'run_call_limit'
        api('start', {'resume': api('records')[0]['path']})
        wait_for(lambda: not api('status')['active'])
        status = api('status')
        assert status['result']['reason'] == 'model_requested_stop', status['result']
        assert any(m.get('text') == 'Saved: '+MARKER+'\n' for m in status['conversation'])
        assert MARKER in api('state')['graph']
        assert docker('exec', '-u', '10001:10001', host, 'cat', HOME+'/work/counter.txt') == '1'
        if browser:
            import shutil
            from playwright.sync_api import sync_playwright, expect
            with sync_playwright() as playwright:
                executable = shutil.which('google-chrome') or shutil.which('chromium')
                with playwright.chromium.launch(**({'executable_path': executable} if executable else {})) as chrome:
                    page = chrome.new_page(viewport={'width': 1440, 'height': 1000})
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(url)
                    page.frame_locator('#graph-frame').get_by_text('Process graph', exact=False).first.wait_for()
                    page.locator('#messages .bubble').filter(has_text='Saved: '+MARKER).wait_for()
                    page.get_by_role('button',name='Configuration',exact=True).click()
                    layout=page.locator('#setting-message_layout')
                    assert layout.input_value()==message_layout
                    assert layout.locator('option').count()==5
                    for key,value in options.items():
                        assert page.locator('#setting-'+key).input_value()==value
                    for tab in ('Configuration', 'Activity', 'Graph'):
                        page.get_by_role('button', name=tab, exact=True).click()
                    # Only this disposable instance: simulate a long journal with
                    # large requests, then retrieve exact payloads through the GUI.
                    record = api('records')[0]['path']
                    fixture = ('import json\nfrom pathlib import Path\n'
                        f'p=Path({record!r})/"events.jsonl"\n'
                        'with p.open("a") as f:\n'
                        ' f.write(json.dumps(dict(event="proposal_rejected",time=900,execution="fixture-rejection",action_started=False))+"\\n")\n'
                        ' f.write(json.dumps(dict(event="tool_requested",time=901,cycle=99,tool=dict(name="shell",call_id="fixture-shell")))+"\\n")\n'
                        ' f.write(json.dumps(dict(event="tool_result",time=902,cycle=99,call_id="fixture-shell",result=dict(ok=True,result=dict(returncode=1))))+"\\n")\n'
                        ' f.write(json.dumps(dict(event="api_request",time=903,cycle=99,call=999))+"\\n")\n'
                        ' f.write(json.dumps(dict(event="api_error",time=904,cycle=99,call=999))+"\\n")\n'
                        ' for i in range(505): f.write(json.dumps(dict(event="fixture",time=i))+"\\n")\n'
                        ' for i in range(2): f.write(json.dumps(dict(event="api_request",time=1000+i,call=i,request=dict(model="large-fixture",input="x"*1100000)))+"\\n")\n')
                    docker('exec', host, PYTHON, '-I', '-c', fixture)
                    page.reload()
                    page.frame_locator('#graph-frame').get_by_text('Process graph', exact=False).first.wait_for()
                    page.get_by_role('button', name='Activity', exact=True).click()
                    expect(page.locator('#activity')).to_be_visible()
                    expect(page.locator('#events tr')).to_have_count(500)
                    page.locator('#events tr').first.locator('summary').click()
                    expect(page.locator('#events pre').first).to_contain_text('large-fixture')
                    assert len(page.locator('#events pre').first.text_content()) > 1_100_000
                    page.get_by_role('button', name='Earlier events', exact=True).click()
                    expect(page.locator('#latest-events')).to_be_enabled()
                    page.get_by_role('button', name='Latest events', exact=True).click()
                    expect(page.locator('#events tr')).to_have_count(500)
                    for key in ('rejected_responses','command_failures','api_failures'):
                        button=page.locator('#failure-'+key)
                        expect(button).to_contain_text(': 1')
                        button.click()
                        expect(button).to_have_attribute('aria-pressed','true')
                        expect(page.locator('#events tr')).to_have_count(1)
                        expect(page.locator('#result')).to_contain_text('model_requested_stop')
                    page.locator('#failure-all').click()
                    expect(page.locator('#events tr')).to_have_count(500)
                    if screenshot:page.screenshot(path=screenshot+'.activity.png')
                    page.get_by_role('button', name='Graph', exact=True).click()
                    page.frame_locator('#graph-frame').get_by_text('Process graph', exact=False).first.wait_for()
                    if screenshot:
                        page.screenshot(path=screenshot)
                    assert not errors, errors
        print('PASS: tool initialization, worker boundary, human exchange, consolidation, server restart, and resume without replay')
    finally:
        docker('rm', '-f', host, provider, check=False)
        docker('volume', 'rm', volume, check=False)
        docker('network', 'rm', name, check=False)
