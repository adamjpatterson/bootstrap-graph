"""Operator-owned instance identity and explicit format compatibility."""
import json
from pathlib import Path

from . import __version__
from .worker import atomic_json

NAME = 'instance.json'
FORMAT = 4
INPUT_FORMAT = 5
PROTOCOL = 'graph_tools_v1'
STATE_FORMAT = 3


def read_manifest(home):
    path = Path(home) / NAME
    if path.is_symlink():
        raise ValueError('Instance manifest must be an Operator-owned regular file, not a symbolic link')
    if not path.exists():
        raise ValueError('Unversioned instance: use the Bootstrap Graph release that created it. No conversion was made.')
    if not path.is_file():
        raise ValueError('Instance manifest must be an Operator-owned regular file')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Invalid instance manifest')
    if type(value.get('instance_format')) is not int or value['instance_format'] not in (FORMAT, INPUT_FORMAT):
        raise ValueError('Unsupported instance format; use a compatible Bootstrap Graph release. No conversion was made.')
    if value.get('execution_protocol') != PROTOCOL or type(value.get('state_format')) is not int or value['state_format'] != STATE_FORMAT:
        raise ValueError('Unsupported instance protocol or state format; use a compatible Bootstrap Graph release. No conversion was made.')
    if not isinstance(value.get('created_with'), str) or not value['created_with'].strip():
        raise ValueError('Instance manifest requires the creating package version')
    if value.get('last_run_with') is not None and (not isinstance(value['last_run_with'], str) or not value['last_run_with'].strip()):
        raise ValueError('Invalid last-run package version in instance manifest')
    # Recognize a retired ledger only to refuse execution, never to migrate it.
    retired = Path(home) / '.native-tools'
    if retired.exists() or retired.is_symlink():
        raise ValueError('Unsupported recovery directory; use the Bootstrap Graph release that created this instance. No conversion was made.')
    return value


def has_inputs(home):
    home = Path(home)
    return any((home / name).exists() or (home / name).is_symlink() for name in
               ('system.md', 'system.ttl', 'initial-graph.ttl', 'instructions.md', 'bootstrap.md', 'state/current', 'current', '.native-tools', '.execution', '.inputs/selected.json', '.inputs/initial.json', '.inputs/initializing.json'))


def initialize_manifest(home):
    """Called under the instance lock, before creating any new instance inputs."""
    home = Path(home)
    path = home / NAME
    if path.exists() or path.is_symlink():
        return read_manifest(home)
    if has_inputs(home):
        return read_manifest(home)  # Refuse to infer an existing instance's provenance.
    value = {'instance_format': FORMAT, 'execution_protocol': PROTOCOL,
             'state_format': STATE_FORMAT, 'created_with': __version__, 'last_run_with': None}
    atomic_json(path, value)
    return value


def record_run(home):
    """Called under the instance lock after execution preflight succeeds."""
    value = read_manifest(home)
    value['last_run_with'] = __version__
    atomic_json(Path(home) / NAME, value)


def enable_input_revisions(home):
    """Explicit initialization/application opts into the revision-aware Host format."""
    value = read_manifest(home)
    if value['instance_format'] != INPUT_FORMAT:
        value['instance_format'] = INPUT_FORMAT
        atomic_json(Path(home)/NAME, value)
