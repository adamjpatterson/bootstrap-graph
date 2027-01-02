"""Operator-owned input drafts and immutable, digest-addressed run instructions.

All mutations use the instance lock. The selected revision is a single atomic
pointer; archived revisions and the initialization snapshot are never replaced.
"""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from rdflib import Literal, URIRef
from rdflib.namespace import RDFS

from .defaults import template_path, runtime_text
from .graph_source import parse_source
from .worker import atomic_json, validate

FIELDS = ('system', 'contract', 'graph', 'base_iri')
DIRECTORY = '.inputs'


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def read_json(path):
    if path.is_symlink():
        raise ValueError(f'Input metadata must not be a symbolic link: {path.name}')
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def directory(home, create=False):
    path = Path(home)/DIRECTORY
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError('Input storage must be an Operator-owned directory')
    if path.exists() and (path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o022):
        raise ValueError('Input storage must be owned by the Host and not writable by others')
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    return path


def selected(home):
    """Read only; do not adopt or repair an older instance on inspection."""
    folder = directory(home)
    pointer = read_json(folder/'selected.json')
    if pointer is None:
        return None
    if not isinstance(pointer, dict) or pointer.get('format') != 1:
        raise ValueError('Unsupported instruction storage format')
    revision = pointer.get('revision')
    if not isinstance(revision, str) or not re.fullmatch(r'[0-9a-f]{64}', revision):
        raise ValueError('Invalid instruction revision pointer')
    revisions = folder/'revisions'
    if revisions.is_symlink():
        raise ValueError('Instruction revisions must not be a symbolic link')
    value = read_json(revisions/(revision+'.json'))
    if not isinstance(value, dict) or fingerprint(value) != revision:
        raise ValueError('Missing or damaged instruction revision')
    return {'revision': revision, 'inputs': value}



def read_revision(home, revision):
    if not isinstance(revision, str) or not re.fullmatch(r'[0-9a-f]{64}', revision):
        raise ValueError('Expected a complete instruction revision digest')
    folder = directory(home)/'revisions'
    if folder.is_symlink():
        raise ValueError('Instruction revisions must not be a symbolic link')
    value = read_json(folder/(revision+'.json'))
    if not isinstance(value, dict) or fingerprint(value) != revision:
        raise ValueError('Missing or damaged instruction revision')
    return {'revision': revision, 'inputs': value}

def defaults(home, workspace):
    base = Path(workspace).absolute().as_uri().rstrip('/')+'/'
    return {'system': template_path('system.md').read_text(encoding='utf-8'),
            'contract': template_path('exchange-contract.md').read_text(encoding='utf-8'),
            'graph': f'@base <{base}> .\n'+template_path('process.ttl').read_text(encoding='utf-8'),
            'base_iri': base}


def purpose(graph, base):
    parsed = parse_source(graph, base)
    values = list(parsed.graph.objects(URIRef('urn:bootstrap:Purpose'), RDFS.comment))
    return str(values[0]) if len(values) == 1 and isinstance(values[0], Literal) else None


def preview(value, new_purpose=None):
    if not isinstance(value, dict):
        raise ValueError('Inputs must be a JSON object')
    value = dict(value)
    if set(value) != set(FIELDS) or any(not isinstance(value[k], str) for k in FIELDS):
        raise ValueError('Inputs require system, contract, graph and base_iri text fields')
    if new_purpose is not None:
        if not isinstance(new_purpose, str) or not new_purpose.strip():
            raise ValueError('Purpose must be nonempty text')
        parsed = parse_source(value['graph'], value['base_iri'])
        subject = URIRef('urn:bootstrap:Purpose')
        if not any(parsed.graph.triples((subject, None, None))):
            raise ValueError('Starting graph must define urn:bootstrap:Purpose')
        parsed.graph.set((subject, RDFS.comment, Literal(new_purpose)))
        # This explicit operator edit may normalize formatting, never relative meanings.
        value['graph'] = parsed.graph.serialize(format='turtle', base=parsed.base)
        value['base_iri'] = parsed.base
    errors = {}
    for name in ('system', 'contract'):
        if not value[name].strip() or '\x00' in value[name]:
            errors[name] = 'Must be nonempty, NUL-free text'
    try:
        if not urlsplit(value['base_iri']).scheme:
            raise ValueError('An absolute base IRI is required')
        URIRef(value['base_iri']).n3()  # Reject characters unsafe in a Turtle IRI reference.
    except ValueError as error:
        errors['base_iri'] = str(error)
    try:
        validate({'graph': value['graph'], 'base_iri': value['base_iri']})
        parsed = parse_source(value['graph'], value['base_iri'])
        current_purpose = purpose(value['graph'], value['base_iri'])
        effective_base = parsed.base
    except (ValueError, SyntaxError) as error:
        errors['graph'] = str(error)
        current_purpose = effective_base = None
    return {'inputs': value, 'valid': not errors, 'errors': errors,
            'purpose': current_purpose, 'effective_base': effective_base}


def inspect(home, workspace, *, include_tools=True):
    home = Path(home)
    initial = home/'initial-graph.ttl'
    transaction = read_json(directory(home)/'initializing.json')
    frozen = transaction is not None or (directory(home)/'initial.json').exists() or (directory(home)/'selected.json').exists() or initial.exists() or initial.is_symlink() or (home/'state/current').exists() or (home/'state/current').is_symlink()
    current = selected(home)
    if current is None and transaction is None and (home/'instance.json').exists():
        from .instance import read_manifest, INPUT_FORMAT
        if read_manifest(home)['instance_format'] == INPUT_FORMAT:
            raise ValueError('Missing selected instruction revision; restore the Operator input metadata from backup')
    installed = defaults(home, workspace)
    if (home/'system.md').is_file():
        installed['system'] = (home/'system.md').read_text(encoding='utf-8')
    if frozen and not initial.is_file():
        installed['graph'] = ''  # Never invent a starting snapshot from current state.
    if initial.is_file():
        installed.update(graph=initial.read_text(encoding='utf-8'), base_iri=initial.absolute().as_uri())
    if current:
        installed = current['inputs']
    if transaction is not None:
        installed = transaction
    draft = read_json(directory(home)/'draft.json')
    value = draft if draft is not None else installed
    checked = preview(value)
    revisions = directory(home)/'revisions'
    history = sorted(p.stem for p in revisions.glob('*.json')) if revisions.is_dir() and not revisions.is_symlink() else []
    # Include effective files and lifecycle so external edits invalidate stale saves.
    digest = fingerprint({'installed': installed, 'draft': draft, 'frozen': frozen,
                          'revision': current['revision'] if current else None,
                          'runtime': (home/'runtime.toml').read_text(encoding='utf-8') if (home/'runtime.toml').is_file() else None})
    from .provider_tools import tools
    return {**checked, **({'tools': tools()} if include_tools else {}), 'home': str(home), 'digest': digest, 'initialized': frozen,
            'editable': {'system': transaction is None, 'contract': transaction is None, 'graph': not frozen, 'purpose': not frozen},
            'initialization_pending': transaction is not None, 'has_saved_draft': draft is not None, 'pending_changes': value != installed,
            'selected_revision': current['revision'] if current else None, 'revisions': history,
            'installed': installed,
            'effect': 'Instruction edits apply on the next Start; Resume uses saved instructions.'}


def check_digest(home, workspace, expected):
    value = inspect(home, workspace)
    if expected != value['digest']:
        raise ValueError('Starting inputs changed; reload and reconcile the draft before saving')
    return value


def save_draft(home, workspace, value, expected):
    current = check_digest(home, workspace, expected)
    checked = preview(value)  # Invalid Turtle is a savable draft, not an executable input.
    if current['initialized'] and any(value[k] != current['installed'][k] for k in ('graph', 'base_iri')):
        raise ValueError('Starting graph is read-only after initialization; create a new instance')
    atomic_json(directory(home, True)/'draft.json', checked['inputs'])
    return inspect(home, workspace)


def publish(home, value):
    """Archive the old and new bundle before atomically selecting the new one."""
    checked = preview(value)
    if not checked['valid']:
        raise ValueError('Invalid starting inputs: '+json.dumps(checked['errors']))
    folder = directory(home, True)
    revisions = folder/'revisions'
    if revisions.is_symlink():
        raise ValueError('Instruction revisions must not be a symbolic link')
    revisions.mkdir(mode=0o700, exist_ok=True)
    revision = fingerprint(value)
    path = revisions/(revision+'.json')
    if path.exists():
        if read_json(path) != value:
            raise ValueError('Damaged instruction revision')
    else:
        atomic_json(path, value)
    from .instance import enable_input_revisions
    enable_input_revisions(home)
    atomic_json(folder/'selected.json', {'format': 1, 'revision': revision})
    return revision


def apply(home, workspace, expected):
    current = check_digest(home, workspace, expected)
    if current['initialization_pending']:
        raise ValueError('Finish initialization before applying instruction edits')
    if not current['initialized']:
        raise ValueError('Initialize the instance to apply its starting inputs')
    if not current['valid']:
        raise ValueError('Invalid starting inputs: '+json.dumps(current['errors']))
    publish(home, current['installed'])  # Preserve pre-edit instructions, including older instances.
    publish(home, current['inputs'])
    (directory(home)/'draft.json').unlink(missing_ok=True)
    return inspect(home, workspace)


def initialize(home, executor, expected):
    from .cli import atomic_write, prepare_worker_directories
    from .instance import initialize_manifest
    current = check_digest(home, executor.workspace, expected)
    folder = directory(home)
    transaction = read_json(folder/'initializing.json')
    if transaction is None:
        if current['initialized']:
            raise ValueError('Starting inputs already initialized')
        checked = preview(current['inputs'])
        if not checked['valid']:
            raise ValueError('Invalid starting inputs: '+json.dumps(checked['errors']))
        # A self-contained seed preserves the base even when copied to another home.
        value = dict(checked['inputs'])
        value['graph'] = f'@base <{value["base_iri"]}> .\n'+value['graph']
        initialize_manifest(home)
        atomic_json(directory(home, True)/'initializing.json', value)
    else:
        value = transaction  # Recover exact validated inputs, never a subsequently edited draft.
        if not preview(value)['valid']:
            raise ValueError('Damaged initialization transaction')
    from .instance import enable_input_revisions
    enable_input_revisions(home)
    prepare_worker_directories(home, executor)
    for name, text in [('system.md', value['system']), ('initial-graph.ttl', value['graph'])]:
        path = Path(home)/name
        if path.exists() or path.is_symlink():
            if path.is_symlink() or path.read_text(encoding='utf-8') != text:
                raise ValueError(f'Initialization conflict at {name}; no existing file replaced')
        else:
            atomic_write(path, text.encode('utf-8'))
    original = directory(home)/'initial.json'
    if not original.exists():
        atomic_json(original, value)
    publish(home, value)
    (directory(home)/'draft.json').unlink(missing_ok=True)
    (directory(home)/'initializing.json').unlink()
    return inspect(home, executor.workspace)


def execution_revision(home, workspace, system, contract):
    """Archive exactly what Start used without silently adopting prepared files."""
    value = inspect(home, workspace, include_tools=False)['installed']
    value = {**value, 'system': system, 'contract': contract}
    folder = directory(home, True)
    revisions = folder/'revisions'
    if revisions.is_symlink():
        raise ValueError('Instruction revisions must not be symbolic links')
    revisions.mkdir(mode=0o700, exist_ok=True)
    revision = fingerprint(value)
    path = revisions/(revision+'.json')
    if path.exists() and read_json(path) != value:
        raise ValueError('Damaged instruction revision')
    if not path.exists():
        atomic_json(path, value)
    return revision


def require_ready(home, workspace):
    folder = directory(home)
    if (folder/'initializing.json').exists():
        raise ValueError('Initialization is incomplete; retry inputs initialize before Start')
    current = inspect(home, workspace, include_tools=False)
    if current['pending_changes']:
        raise ValueError('Starting-input draft is not applied; apply or discard it before Start')


def operate(home, *, local=False, action='show', value=None, expected=None,
            configuration=None, target=None, new_purpose=None, revision=None):
    """Shared CLI/API boundary. Reads and previews never initialize or start work."""
    import tomllib
    from .cli import absolute, instance_lock, validate_configuration, atomic_write
    from .executor import Executor
    from .instance import initialize_manifest, has_inputs, read_manifest
    home = absolute(home)
    if new_purpose is not None and action != 'preview':
        raise ValueError('Use preview with purpose, then save the returned inputs')
    if target is not None and action != 'clone':
        raise ValueError('A target is only accepted by clone')
    if value is not None and action not in ('preview', 'validate', 'save', 'clone'):
        raise ValueError('This operation uses the inspected draft; omit supplied inputs')
    config_text = configuration if configuration is not None else ((home/'runtime.toml').read_text(encoding='utf-8') if (home/'runtime.toml').is_file() else runtime_text())
    config = tomllib.loads(config_text)
    workspace = absolute(home/config.get('workspace', 'work'))
    if action == 'show' and revision is not None:
        return read_revision(home, revision)
    if revision is not None:
        raise ValueError('Instruction revision selection is read-only; use show')
    if action == 'show':
        return inspect(home, workspace)
    if action == 'preview':
        return preview(value, new_purpose)
    if action not in ('save', 'validate', 'reset', 'discard', 'apply', 'initialize', 'clone'):
        raise ValueError('Unknown starting-input operation')
    validate_configuration(config)
    if action == 'validate':
        return preview(value if value is not None else inspect(home, workspace)['inputs'])
    home.mkdir(parents=True, exist_ok=True, mode=0o755)
    if os.geteuid() == 0 and (home.stat().st_uid != 0 or home.stat().st_mode & 0o022):
        raise ValueError('Input edits require a protected Host-owned instance directory')
    with instance_lock(home):
        if has_inputs(home) or (home/'instance.json').exists():
            read_manifest(home)
        if action != 'initialize' and inspect(home, workspace)['initialization_pending']:
            raise ValueError('Finish initialization before changing starting inputs')
        if action == 'save':
            return save_draft(home, workspace, value, expected)
        if action == 'discard':
            check_digest(home, workspace, expected)
            (directory(home)/'draft.json').unlink(missing_ok=True)
            return inspect(home, workspace)
        if action == 'reset':
            current = check_digest(home, workspace, expected)
            replacement = defaults(home, workspace)
            if current['initialized']:
                replacement.update({k: current['installed'][k] for k in ('graph', 'base_iri')})
            return save_draft(home, workspace, replacement, expected)
        if action == 'apply':
            return apply(home, workspace, expected)
        if action == 'clone':
            current = check_digest(home, workspace, expected)
            checked = preview(value if value is not None else current['inputs'])
            if not checked['valid']:
                raise ValueError('Validate the selected inputs before creating an instance')
            if target is None:
                raise ValueError('A new target directory is required')
            destination = absolute(target)
            destination.mkdir(mode=0o755)  # Exclusive; no merge or overwrite.
            # Copy inputs only: no runtime settings, credentials, state, history or workspace.
            atomic_json(directory(destination, True)/'draft.json', checked['inputs'])
            return {'home': str(destination), 'initialized': False, 'source_home': str(home),
                    'copied': list(FIELDS), 'base_policy': 'Preserved: relative IRIs retain their source meanings.'}
        executor = Executor(workspace, home/'state', config.get('worker_user'), local,
                            config.get('tool_timeout', 60), config.get('output_limit', 32000))
        current = check_digest(home, workspace, expected)
        if not (home/'runtime.toml').exists():
            if not current['valid']:
                raise ValueError('Validate starting inputs before initialization')
            initialize_manifest(home)
            atomic_write(home/'runtime.toml', config_text.encode('utf-8'))
            expected = inspect(home, workspace)['digest']
        elif (home/'runtime.toml').read_text(encoding='utf-8') != config_text:
            raise ValueError('Save runtime configuration before initializing')
        return initialize(home, executor, expected)
