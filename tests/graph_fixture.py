"""Small valid process graphs for state and CLI tests."""


def process_graph(entry='urn:test:Start', extra=''):
    return f'''@prefix q: <urn:bootstrap:> .
q:Process q:entryPoint <{entry}> .
<{entry}> a q:Operation ; q:procedure "Carry out the fixture task." .
{extra}
'''


def initialize_instance(home, workspace=None, state_dir=None):
    """Create active state explicitly for tests whose subject is already running."""
    from pathlib import Path
    from bootstrap_graph.cli import initialize_state
    from bootstrap_graph.executor import Executor

    home = Path(home)
    executor = Executor(workspace or home/'work', state_dir or home/'state', local=True)
    executor.call('prepare_workspace')
    return initialize_state(home, executor)


def save_arguments(state, source=None, reason='test'):
    """Bind a test save to the same source identity checked by the real worker."""
    import hashlib
    import uuid

    return dict(expected_revision=state['revision'],
                expected_digest=hashlib.sha256(state['graph'].encode('utf-8')).hexdigest(),
                expected_base=state.get('base_iri'),
                transaction_id=uuid.uuid4().hex,
                source=state['graph'] if source is None else source, reason=reason)
