"""Validate Host-owned recovery records without repairing or converting them."""
import json
import math
from pathlib import Path

from .instance import PROTOCOL
from .message_layout import SETTINGS, settings
from .messaging import valid_id, message_text
from .sampling import sampling_parameters

SESSION_FORMAT = 2
CHECKPOINT_FORMAT = 3
PUBLICATION_EVENTS = {'proposal_rejected', 'tool_result', 'cycle_finished',
                      'exchange_commit', 'cycle_started'}


def _require(condition, field):
    if not condition:
        raise ValueError('Invalid recovery ' + field)


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and '\x00' not in value


def _identity(value, field):
    _require(isinstance(value, dict), field)
    _require(_text(value.get('revision')), field + '.revision')
    digest = value.get('digest')
    _require(isinstance(digest, str) and len(digest) == 64
             and all(c in '0123456789abcdef' for c in digest), field + '.digest')
    _require('base_iri' in value and (value['base_iri'] is None or _text(value['base_iri'])), field + '.base_iri')


def validate_publication(value):
    _require(isinstance(value, dict), 'session.outbox')
    _require(valid_id(value.get('ticket')), 'session.outbox.ticket')
    _require(_text(value.get('record')) and Path(value['record']).is_absolute(), 'session.outbox.record')
    _require(type(value.get('offset')) is int and value['offset'] >= 0, 'session.outbox.offset')
    events = value.get('events')
    _require(isinstance(events, list) and bool(events), 'session.outbox.events')
    for index, event in enumerate(events):
        _require(isinstance(event, dict), 'session.outbox.event')
        _require(event.get('event_id') == value['ticket'] + ':' + str(index), 'session.outbox.event_id')
        _require(isinstance(event.get('event'), str) and event['event'] in PUBLICATION_EVENTS,
                 'session.outbox.event kind')
        stamp = event.get('time')
        _require(type(stamp) in (int, float) and math.isfinite(stamp), 'session.outbox.event time')
        _require(type(event.get('cycle')) is int and event['cycle'] >= 1, 'session.outbox.event cycle')
        if event['event'] == 'tool_result':
            _require(_text(event.get('call_id')), 'session.outbox.call_id')
            _require(isinstance(event.get('result'), dict) and type(event['result'].get('ok')) is bool,
                     'session.outbox.tool result')
        elif event['event'] == 'proposal_rejected':
            _require(isinstance(event.get('error'), str) and event.get('action_started') is False,
                     'session.outbox.rejection')
        else:
            _require(_text(event.get('revision')), 'session.outbox.revision')
    return value


def validate_session(value):
    _require(isinstance(value, dict), 'session: expected a JSON object')
    _require(type(value.get('version')) is int, 'session.version')
    if value['version'] != SESSION_FORMAT or value.get('policy') != PROTOCOL:
        raise ValueError('Unsupported recovery session format; use a compatible release. No conversion was made.')
    worker = value.get('worker')
    _require(isinstance(worker, dict), 'session.worker')
    for key in ('workspace', 'state_dir'):
        _require(_text(worker.get(key)), 'session.worker.' + key)
    _require(worker.get('worker_user') is None or _text(worker['worker_user']), 'session.worker.worker_user')
    for key in ('instructions', 'model', 'invocation'):
        _require(_text(value.get(key)), 'session.' + key)
    _require(value.get('reasoning_effort') is None or _text(value['reasoning_effort']), 'session.reasoning_effort')
    _require(value.get('base_url') is None or _text(value['base_url']), 'session.base_url')
    _require(isinstance(value.get('sampling_parameters'), dict), 'session.sampling_parameters')
    sampling_parameters(value['sampling_parameters'])
    options = value.get('options')
    _require(isinstance(options, dict) and options.keys() == SETTINGS.keys(), 'session.options')
    settings(options)
    _require(isinstance(value.get('tools'), list) and all(isinstance(t, dict) for t in value['tools']),
             'session.tools')
    _identity(value.get('bound'), 'session.bound')
    _require(isinstance(value.get('context'), dict), 'session.context')
    _require(isinstance(value.get('history'), list) and bool(value['history']), 'session.history')
    for key, minimum in (('cycle', 1), ('calls', 0), ('cycle_calls', 0)):
        _require(type(value.get(key)) is int and value[key] >= minimum, 'session.' + key)
    _require(value['cycle_calls'] <= value['calls'], 'session call counters')
    _require(type(value.get('require_consolidation')) is bool, 'session.require_consolidation')
    if 'check_consolidation_size' in value:
        _require(type(value['check_consolidation_size']) is bool, 'session.check_consolidation_size')
    _require(value.get('ended') in (None, 'stop', 'wait'), 'session.ended')
    identifiers = value.get('seen_calls')
    _require(isinstance(identifiers, list) and all(_text(i) and len(i) <= 256 for i in identifiers),
             'session.seen_calls')
    _require(len(set(identifiers)) == len(identifiers), 'session.seen_calls duplicates')
    _require(isinstance(value.get('active_inputs'), list), 'session.active_inputs')
    for item in value['active_inputs']:
        _require(isinstance(item, dict) and item.get('role') == 'user' and item.get('_origin') == 'human',
                 'session.active_inputs message')
        content = item.get('content')
        _require(isinstance(content, list) and bool(content), 'session.active_inputs content')
        for part in content:
            _require(isinstance(part, dict) and part.get('type') == 'input_text'
                     and isinstance(part.get('text'), str), 'session.active_inputs text')
    delivered = value.get('delivered_human')
    _require(isinstance(delivered, list), 'session.delivered_human')
    seen = set()
    for item in delivered:
        _require(isinstance(item, dict) and valid_id(item.get('id')) and item['id'] not in seen,
                 'session.delivered_human identity')
        message_text(item.get('text'), allow_empty=True)
        _require(item.get('reply_to') is None or valid_id(item['reply_to']), 'session.delivered_human reply')
        seen.add(item['id'])
    _require('pending' in value and 'outbox' in value, 'session recovery fields')
    pending = value['pending']
    if pending is not None:
        _require(isinstance(pending, dict) and valid_id(pending.get('ticket')), 'session.pending')
        _require(pending.get('phase') in ('prepared', 'committing_graph', 'graph_committed', 'executing', 'outcome'),
                 'session.pending phase')
        _require(isinstance(pending.get('items'), list) and isinstance(pending.get('calls'), list),
                 'session.pending output')
        _require(pending.get('error') is None or isinstance(pending['error'], str), 'session.pending error')
        _require(_text(pending.get('records')) and Path(pending['records']).is_absolute(),
                 'session.pending records')
        _identity(pending.get('bound'), 'session.pending bound')
        if pending['phase'] == 'outcome':
            _require(isinstance(pending.get('outcomes'), list), 'session.pending outcomes')
            if not pending.get('saved_bound'):
                _require(isinstance(pending.get('feedback'), str), 'session.pending feedback')
    if value['outbox'] is not None:
        _require(pending is None, 'session: pending action and completed publication overlap')
        validate_publication(value['outbox'])
    from .provider_tools import ResponsesAdapter
    ResponsesAdapter.validate_history(value['history'])
    return value


def read_session(home):
    """Read an existing ledger during preflight, without creating recovery files."""
    path = Path(home)/'.execution'/'session.json'
    if not path.exists() and not path.is_symlink():
        return None
    return validate_session(json.loads(path.read_text(encoding='utf-8')))


def validate_checkpoint(value):
    _require(isinstance(value, dict), 'checkpoint: expected a JSON object')
    if (type(value.get('state_format')) is not int or value['state_format'] != CHECKPOINT_FORMAT
            or value.get('history_format') != PROTOCOL or value.get('execution_policy') != PROTOCOL):
        raise ValueError('Unsupported recovery checkpoint format; use a compatible release. No conversion was made.')
    _require(isinstance(value.get('status'), str), 'checkpoint.status')
    _require(value.get('reason') is None or isinstance(value['reason'], str), 'checkpoint.reason')
    for key, minimum in (('cycle', 1), ('calls', 0)):
        _require(type(value.get(key)) is int and value[key] >= minimum, 'checkpoint.' + key)
    _require(isinstance(value.get('session'), dict), 'checkpoint.session')
    validate_session(value['session'])
    _require(_text(value.get('instructions')) and value['instructions'] == value['session']['instructions'],
             'checkpoint.instructions')
    _require(_text(value.get('ledger')) and Path(value['ledger']).is_absolute(), 'checkpoint.ledger')
    return value
