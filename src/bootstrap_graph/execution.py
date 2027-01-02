"""Durable tool actions with retained Turtle assertion messages."""
import copy
import fcntl
import json
from contextlib import contextmanager
from pathlib import Path
from .message_layout import settings, SETTINGS, seed_context, source_identity, validate_context
from .conversation import graph_messages
from .defaults import template_path
from .diagnostics import api_error_details
from .retries import classify, retry_after
import uuid

from bootstrap_graph.execution_errors import ContextConflict
from bootstrap_graph.runtime import Journal, RuntimeServices
from bootstrap_graph.worker import atomic_json
from bootstrap_graph.messaging import message_text, valid_id
from .provider_tools import ResponsesAdapter
from .graph_edits import prepare_graph

from .instance import PROTOCOL as POLICY, read_manifest
from .recovery import SESSION_FORMAT, validate_session, validate_checkpoint


class UncertainExecution(RuntimeError):
    """The Host cannot establish whether a claimed command finished."""


def seed(state):
    return dict(role='user', _origin='seed', content=[dict(type='input_text', text=state['graph'])])


class Runtime(RuntimeServices):
    def __init__(self, *args, fault=None, fresh_start=False, **kwargs):
        self.inbox_ack = kwargs.pop('inbox_ack', lambda identifiers: None)
        self.presentation_options = settings({key:kwargs.pop(key,default) for key,default in SETTINGS.items()})
        super().__init__(*args, **kwargs)
        self.adapter = ResponsesAdapter(self.model)
        self.directory = Path(self.instance_home) / '.execution'
        read_manifest(self.instance_home)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        self.path = self.directory / 'session.json'
        self.fault = fault or (lambda stage: None)
        self.fresh_start = fresh_start
        self.cycle = 1
        self.session = None

    @contextmanager
    def locked(self):
        with (self.directory / '.lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def persist(self):
        atomic_json(self.path, self.session)

    def publish_events(self):
        publication = self.session.get('outbox')
        if publication is None:
            return
        journal = (self.journal if Path(publication['record']) == self.journal.directory.absolute()
                   else Journal.reopen(publication['record']))
        journal.publish(publication, self.fault)
        self.fault('journal_published')
        self.session['outbox'] = None
        self.persist()

    def load(self):
        state = self.executor.call('read_state')
        worker = dict(workspace=str(self.executor.workspace), state_dir=str(self.executor.state_dir),
                      worker_user=self.executor.worker_user)
        if not self.path.exists():
            self.session = dict(version=SESSION_FORMAT, policy=POLICY, worker=worker, instructions=self.instructions,
                model=self.model.model, reasoning_effort=self.model.reasoning_effort,
                sampling_parameters=getattr(self.model, 'sampling_parameters', {}),
                tools=self.adapter.tool_definitions(),
                bound=source_identity(state), context=seed_context(state), history=[seed(state)], options=self.presentation_options, base_url=getattr(self.model,'base_url',None), invocation=self.journal.directory.name, seen_calls=[], pending=None,
                cycle=1, calls=0, cycle_calls=0, require_consolidation=False, ended=None,
                delivered_human=[], active_inputs=[], outbox=None)
            self.persist()
        else:
            self.session = validate_session(json.loads(self.path.read_text()))
            s = self.session
            if not self.fresh_start and (s.get('worker') != worker
                    or s.get('instructions') != self.instructions or s.get('model') != self.model.model
                    or s.get('reasoning_effort') != self.model.reasoning_effort
                    or s.get('sampling_parameters') != getattr(self.model, 'sampling_parameters', {})):
                raise ContextConflict('Execution checkpoint configuration changed')
            if s.get('worker')!=worker:
                raise ContextConflict('Execution session format or worker changed')
            if not self.fresh_start and (s.get('options') != self.presentation_options or s.get('base_url') != getattr(self.model,'base_url',None)):
                raise ContextConflict('Execution checkpoint roles or endpoint changed')
            if not s.get('pending'):validate_context(s['context'], state)
            if s.get('tools') != self.adapter.tool_definitions():
                raise ContextConflict('Tool definitions changed')
            self.adapter.validate_history(s['history'])
            if not s.get('pending') and s['bound'] != source_identity(state):
                raise ContextConflict('Graph changed outside this session')
            self.publish_events()
            if self.fresh_start:
                if s.get('pending'):
                    raise ContextConflict('Unresolved execution transaction requires inspection before Start')
                s.update(instructions=self.instructions,model=self.model.model,reasoning_effort=self.model.reasoning_effort,
                         sampling_parameters=getattr(self.model,'sampling_parameters',{}),options=self.presentation_options,
                         base_url=getattr(self.model,'base_url',None))
                s['history'] = graph_messages(state, s['context'], self.presentation_options)
                s['ended'] = None
                s['cycle'] = 1
                s['invocation'] = self.journal.directory.name
                s['cycle_calls'] = 0
                s['require_consolidation'] = False
                s['active_inputs'] = []
                s['check_consolidation_size'] = False
                self.persist()
        self.cycle = self.session['cycle']
        self.calls = 0
        return state

    def checkpoint(self, status, reason=None):
        s = self.session
        self.journal.checkpoint(execution_policy=POLICY, status=status, reason=reason,
            cycle=s['cycle'], calls=self.calls, ledger=str(self.path), history_format=POLICY,
            instructions=self.instructions, session=copy.deepcopy(s), **self.presentation_options)

    def pause(self, reason):
        self.journal.event('paused', durable=True, reason=reason, cycle=self.session['cycle'], calls=self.calls)
        self.checkpoint('paused', reason)
        return dict(status='paused', reason=reason, calls=self.calls, cycles=self.session['cycle'])

    def receive(self, response):
        s = self.session
        items, calls, error = self.adapter.output_items(response, set(s['seen_calls']))
        s['pending'] = dict(ticket=uuid.uuid4().hex, bound=copy.deepcopy(s['bound']),
                            items=items, calls=calls, error=error, phase='prepared', records=str(self.journal.directory))
        self.persist()
        self.fault('intent_saved')

    def preflight(self, pending, state):
        if pending['error']:
            return pending['error']
        call = pending['calls'][0] if pending['calls'] else None
        if self.session['require_consolidation'] and (not call or call['name'] not in ('edit_graph', 'consolidate')):
            return 'Context budget requires edit_graph preparation or consolidate; NOT EXECUTED, no graph changes saved.'
        try:
            if call and call['name'] == 'shell' and (not call['input'].strip() or '\x00' in call['input']):
                raise ValueError('shell requires nonempty NUL-free code')
            if call and call['name'] in ('send_message', 'request_message'):
                message_text(call['input'])
            proposal = prepare_graph({**state, '_context':self.session['context']}, pending['items'], call)
        except (ValueError, SyntaxError) as error:
            return 'NOT EXECUTED; no graph changes saved: ' + str(error)
        pending['graph'] = proposal.source
        pending['spans'] = proposal.spans
        pending['directive'] = proposal.directive
        pending['pruned'] = proposal.pruned
        pending['graph_changed'] = proposal.source != state['graph']
        return None

    def validate_pending(self, pending):
        if not isinstance(pending,dict) or not valid_id(pending.get('ticket')):
            raise ContextConflict('Invalid execution ticket')
        try:
            items,calls,error=self.adapter.output_items(dict(status='completed',output=pending['items']),set(self.session['seen_calls']))
            if calls!=pending['calls'] or error!=pending['error']:
                raise ValueError('Pending output differs from its parsed calls')
            if pending['phase'] in ('committing_graph','graph_committed','executing') or pending.get('saved_bound'):
                if (not isinstance(pending['graph'],str) or pending['directive'] not in ('append','consolidate','stop','wait')
                        or type(pending['pruned']) is not int or pending['pruned']<0):
                    raise ValueError('Incomplete prepared graph')
                proposal=dict(revision=None,graph=pending['graph'],base_iri=pending['bound'].get('base_iri'))
                validate_context(dict(version=4,**source_identity(proposal),spans=pending['spans']),proposal)
            if pending['phase'] in ('graph_committed','executing') or pending.get('saved_bound'):
                if pending['saved_context']['digest']!=pending['saved_bound']['digest']:
                    raise ValueError('Committed graph provenance differs')
            if pending['phase']=='executing' and (len(calls)!=1 or calls[0]['name'] not in ('shell','send_message','request_message')):
                raise ValueError('Only external actions have execution claims')
            if pending['phase']=='outcome' and (len(pending['outcomes'])!=len(calls) or
                    any(not isinstance(x,dict) or type(x.get('ok')) is not bool for x in pending['outcomes'])):
                raise ValueError('Missing execution outcomes')
        except (ValueError,KeyError,TypeError) as error:
            raise ContextConflict('Invalid pending execution transaction') from error

    def advance(self):
        p = self.session['pending']
        if not p:
            return
        self.validate_pending(p)
        state = self.executor.call('read_state')
        phase = p.get('phase')
        if phase not in ('prepared', 'committing_graph', 'graph_committed', 'executing', 'outcome') or p.get('bound') != self.session['bound']:
            raise ContextConflict('Invalid pending execution transaction')
        if phase == 'prepared':
            if source_identity(state) != p['bound']:
                raise ContextConflict('Model-visible graph changed before execution')
            error = self.preflight(p, state)
            if error:
                p['outcomes'] = [dict(ok=False, error=error) for _ in p['calls']]
                p['feedback'] = error
                p['phase'] = 'outcome'
                self.persist()
            else:
                p['phase'] = 'committing_graph'
                self.persist()
                self.fault('graph_intent_saved')
        if p['phase'] == 'committing_graph':
            self.commit_graph(p)
        if p['phase'] == 'graph_committed':
            state = self.executor.call('read_state')
            if source_identity(state) != p['saved_bound']:
                raise ContextConflict('Graph changed before action dispatch')
            call = p['calls'][0] if p['calls'] else None
            if call:
                self.journal.event('tool_requested', durable=True, cycle=self.session['cycle'],
                    source='tools', tool=dict(name=call['name'], call_id=call['call_id'],
                        execution=p['ticket'], arguments=json.dumps(
                            {'input':call['input']} if call['type']=='custom_tool_call' else {}, ensure_ascii=False)))
            if call and call['name'] in ('shell', 'send_message', 'request_message'):
                p['phase'] = 'executing'
                self.persist()
                self.fault('action_claimed')
                self.execute_external(p, call)
            else:
                receipt = dict(ok=True, revision=state['revision'], directive=p['directive'],
                               pruned=p['pruned'], graph_changed=p['graph_changed'])
                if p.get('retention_warning'):
                    receipt['retention_warning'] = p['retention_warning']
                p['outcomes'] = [receipt] if call else []
                p['feedback'] = json.dumps(receipt, ensure_ascii=False)
                p['phase'] = 'outcome'
                self.persist()
                self.fault('outcome_saved')
        elif p['phase'] == 'executing':
            raise UncertainExecution('External action claimed without durable outcome; do not replay')
        if p['phase'] != 'outcome':
            raise ContextConflict('Missing durable execution outcome')
        self.finish_pending(p)

    def commit_graph(self, pending):
        state = self.executor.call('read_state')
        if pending['graph_changed']:
            transaction = pending['ticket'] + ':graph'
            if (state.get('transaction_id') == transaction and state.get('parent') == pending['bound']['revision']
                    and state['graph'] == pending['graph'] and state.get('base_iri') == pending['bound']['base_iri']):
                pass  # Recover a known save, never infer it from graph text alone.
            elif source_identity(state) == pending['bound']:
                state = self.executor.call('save_graph', dict(expected_revision=state['revision'],
                    expected_digest=pending['bound']['digest'], expected_base=state.get('base_iri'),
                    source=pending['graph'], reason='Turtle assertions', transaction_id=transaction))
                self.fault('graph_saved')
            else:
                raise ContextConflict('Graph save disagrees with the model-visible transaction')
        elif source_identity(state) != pending['bound']:
            raise ContextConflict('Graph changed before operation')
        pending['saved_bound'] = source_identity(state)
        pending['saved_context'] = dict(version=4, **source_identity(state), spans=pending['spans'])
        validate_context(pending['saved_context'], state)
        if state.get('retention_warning'):
            pending['retention_warning'] = state['retention_warning']
        pending['phase'] = 'graph_committed'
        self.persist()
        self.fault('graph_commit_recorded')

    def execute_external(self, pending, call):
        try:
            self._execute_external(pending, call)
        except Exception as error:
            if pending['phase']=='executing':
                self.journal.event('tool_result',durable=True,cycle=self.cycle,call_id=call['call_id'],
                    result=dict(ok=False,error_type=type(error).__name__,execution_unknown=True))
            raise

    def _execute_external(self, pending, call):
        name, body = call['name'], call['input']
        if name == 'shell':
            result = self.executor.call('shell', {'command': body})
        elif name == 'send_message':
            result = self.send_message(body, self.session['cycle'], call['call_id'])
        else:
            result = self.request_message(body, self.session['cycle'], call['call_id'])
            if result.get('status') == 'answered':
                text = json.dumps(dict(type='operator_answer', question=body,
                    answer=result['answer'], message_id=result['message_id']), ensure_ascii=False)
                pending['external_reply'] = dict(role='user', _origin='human', content=[dict(type='input_text', text=text)])
        pending['outcomes'] = [dict(ok=True, result=result)]
        pending['phase'] = 'outcome'
        self.persist()
        self.fault('outcome_saved')

    def finish_pending(self, pending):
        s = self.session
        if len(pending.get('outcomes', [])) != len(pending['calls']):
            raise ContextConflict('Execution outcomes do not match calls')
        state = self.executor.call('read_state')
        expected = pending.get('saved_bound', pending['bound'])
        if source_identity(state) != expected:
            raise ContextConflict('Graph changed before execution transaction completion')
        # Tool output is persisted before any context reset. Recovery repeats this
        # bookkeeping, never the action. Keep provider items opaque and unchanged.
        history = copy.deepcopy(s['history']) + pending['items']
        for call, outcome in zip(pending['calls'], pending['outcomes']):
            history.append(self.adapter.result(call, outcome))
        if not pending['calls']:
            history.append(dict(role='user', _origin='host', content=[dict(type='input_text', text=pending['feedback'])]))
        directive = pending.get('directive') if pending.get('saved_bound') else None
        # Close the exchange durably before removing it from active context.
        # This private record is not supplied again to the model after consolidation.
        closed = Path(pending['records']) / 'exchanges'
        closed.mkdir(mode=0o700, exist_ok=True)
        record = dict(ticket=pending['ticket'], items=pending['items'],
                      results=history[len(s['history'])+len(pending['items']):],
                      bound=expected, directive=directive)
        path = closed / (pending['ticket'] + '.json')
        if path.exists() and json.loads(path.read_text()) != record:
            raise ContextConflict('Completed exchange record disagrees')
        atomic_json(path, record)
        self.fault('exchange_closed')
        active = copy.deepcopy(s['active_inputs'])
        if pending.get('external_reply'):
            active.append(pending['external_reply'])
        if directive == 'consolidate':
            history = graph_messages(state, pending['saved_context'], self.presentation_options) + active
            # The completed exchange is removed, including its tool
            # receipt. Preserve an explicit Host acknowledgement after retained
            # requests so a one-time consolidation request is not left looking
            # unfulfilled. This is context metadata, never a graph assertion.
            receipt = dict(type='consolidation_completed', status='completed',
                           execution=pending['ticket'], revision=state['revision'],
                           cycle=s['cycle'] + 1,
                           message='Consolidation completed. Continue with the post-consolidation work; do not repeat it solely because a retained request asks for consolidation.')
            history.append(dict(role='user', _origin='host',
                                content=[dict(type='input_text',text=json.dumps(receipt,ensure_ascii=False))]))
        s['active_inputs'] = active
        s['history'] = history
        s['seen_calls'].extend(c['call_id'] for c in pending['calls'])
        s['bound'] = source_identity(state)
        if pending.get('saved_context'):s['context'] = pending['saved_context']
        s['pending'] = None
        if directive == 'consolidate':
            s['check_consolidation_size'] = bool(s['require_consolidation'])
            s['cycle'] += 1
            s['cycle_calls'] = 0
            s['require_consolidation'] = False
        elif directive in ('stop', 'wait'):
            s['ended'] = directive
        events = []
        if not pending.get('saved_bound'):
            events.append(dict(event='proposal_rejected', cycle=self.cycle, execution=pending['ticket'],
                call_ids=[c['call_id'] for c in pending['calls']], error=pending['feedback'], action_started=False))
        for call, outcome in zip(pending['calls'], pending['outcomes']):
            events.append(dict(event='tool_result', cycle=self.cycle,
                               call_id=call['call_id'], result=outcome, recovered=False))
        if directive in ('consolidate', 'stop', 'wait'):
            events.append(dict(event='cycle_finished', cycle=self.cycle, cause=directive,
                               continue_running=directive == 'consolidate', revision=state['revision']))
        if pending.get('graph_changed'):
            events.append(dict(event='exchange_commit', cycle=self.cycle, revision=state['revision']))
        if directive == 'consolidate':
            events.append(dict(event='cycle_started', cycle=s['cycle'], revision=state['revision']))
        s['outbox'] = self.journal.publication(pending['ticket'], events)
        self.persist()
        self.fault('transaction_completed')
        self.publish_events()
        self.cycle = s['cycle']

    def deliver_inputs(self):
        s = self.session
        incoming = self.inbox()
        known = {x['id']:x for x in s['delivered_human']}
        accepted=[];new=[]
        for raw in incoming:
            item={k:raw.get(k) for k in ('id','text','reply_to')}
            if not valid_id(item['id']):raise ValueError('Invalid human message identity')
            message_text(item['text'], allow_empty=True)
            if item['id'] in known:
                if known[item['id']] != item:raise ContextConflict('Human message ID reused with changed content')
            else:
                msg=dict(role='user',_origin='human',content=[dict(type='input_text',text=json.dumps(item,ensure_ascii=False))])
                s['history'].append(msg);s['active_inputs'].append(copy.deepcopy(msg))
                s['delivered_human'].append(item);known[item['id']]=item;new.append(item)
            accepted.append(item['id'])
        self.persist()  # Acceptance precedes GUI/API acknowledgement.
        self.inbox_ack(accepted)
        for item in new:self.journal.event('human_message_delivered',durable=True,cycle=self.cycle,
            message_id=item['id'],text=item['text'],reply_to=item['reply_to'])

    def run(self, resume=None):
        self.fresh_start = resume is None and self.path.exists()
        if resume:
            validate_checkpoint(resume)
            self.instructions = resume['instructions']
            current = validate_session(json.loads(self.path.read_text()))
            if current != resume['session']:raise ContextConflict('Execution session changed after pause')
        with self.locked():
            state = self.load()
            self._start_calls = self.session['calls']
            self._start_cycle = self.session['cycle']
            self._start_cycle_calls = self.session['cycle_calls']
            self.journal.event('started', execution_policy=POLICY)
            self.journal.event('cycle_resumed' if resume else 'cycle_started',cycle=self.cycle,revision=state['revision'])
            retries = 0
            retry_deadline = 0
            retry_request = None
            try:
                self.advance()
                while True:
                    s = self.session
                    self.cycle = s['cycle']
                    if s['ended']:
                        self.journal.event('stopped',durable=True,reason='model_requested_'+s['ended'],cycle=self.cycle,calls=self.calls)
                        self.checkpoint('stopped')
                        return dict(status='waiting' if s['ended'] == 'wait' else 'stopped',
                                    reason='model_requested_' + s['ended'], calls=self.calls, cycles=s['cycle'])
                    if s['cycle'] - self._start_cycle >= self.limits.max_cycles:
                        return self.pause('cycle_limit')
                    if self.should_stop():
                        return self.pause('operator_stop')
                    # Per-launch call allowance; persisted absolute counters remain
                    # observable and Resume does not rewrite historical requests.
                    if s['calls'] - self._start_calls >= self.limits.max_calls:
                        return self.pause('run_call_limit')
                    prior_calls = self._start_cycle_calls if s['cycle'] == self._start_cycle else 0
                    if s['cycle_calls'] - prior_calls >= self.limits.max_calls_per_cycle:
                        return self.pause('cycle_call_limit')
                    if retries == 0:self.deliver_inputs()
                    self.adapter.validate_history(s['history'])
                    request = retry_request if retries else self.adapter.prepare_request(self.instructions, s['history'], self.limits.max_output_tokens, self.presentation_options)
                    size = len(json.dumps(request, ensure_ascii=False).encode())
                    if size > self.limits.max_input_bytes:
                        return self.pause('input_size_limit')
                    threshold = int(self.limits.max_input_bytes * self.limits.consolidation_input_ratio)
                    if s.get('check_consolidation_size'):
                        if size >= threshold:
                            return self.pause('consolidation_size_limit')
                        s['check_consolidation_size'] = False
                        self.persist()
                    if size >= threshold and not s['require_consolidation']:
                        s['require_consolidation'] = True
                        s['history'].append(dict(role='user', _origin='host', content=[dict(type='input_text',
                            text=self.consolidation_notice())]))
                        self.persist()
                        continue
                    deadline = max(retry_deadline, (self.last_call + self.limits.min_call_interval) if self.last_call is not None else 0)
                    if deadline > self.clock():
                        self.sleep(deadline - self.clock())
                    if self.should_stop():
                        return self.pause('operator_stop')
                    s['calls'] += 1
                    self.calls += 1
                    s['cycle_calls'] += 1
                    self.last_call = self.clock()
                    self.persist()
                    self.checkpoint('before_api')
                    self.journal.event('api_request', durable=True, cycle=s['cycle'], call=self.calls, request=request, input_bytes=size)
                    try:
                        response = self.adapter.respond_request(request)
                    except Exception as error:
                        retryable,status = classify(error)
                        self.journal.event('api_error',cycle=self.cycle,call=self.calls,retryable=retryable,
                            status_code=status,error_type=type(error).__name__,
                            **api_error_details(error,getattr(getattr(self.model,'client',None),'api_key',None)))
                        if retryable and retries < self.retry_policy.api_retries:
                            retries += 1
                            delay=self.retry_policy.delay(retries,self.random_value(),retry_after(error,self.wall_clock()))
                            retry_deadline=self.clock()+delay;retry_request=request
                            self.journal.event('api_retry_scheduled',cycle=self.cycle,call=self.calls,retry=retries,delay_seconds=delay)
                            continue
                        return self.pause('api_error')
                    retries=0;retry_deadline=0;retry_request=None
                    self.journal.event('api_response', durable=True, cycle=s['cycle'], call=self.calls, response=response)
                    try:
                        self.receive(response)
                    except ValueError as error:
                        self.journal.event('protocol_error', error=str(error))
                        return self.pause('invalid_response')
                    self.advance()
                    self.checkpoint('between_calls')
            except UncertainExecution:
                return self.pause('execution_uncertain')
            except (ContextConflict, ValueError, RuntimeError, OSError) as error:
                self.journal.event('execution_error', error_type=type(error).__name__)
                return self.pause('execution_error')

    @staticmethod
    def consolidation_notice():
        text=template_path('consolidation-request.md').read_text(encoding='utf-8').strip()
        if not text:raise ValueError('Empty consolidation notice')
        return text


def load_resume(directory, executor, model, local, base_url=None, **options):
    from .resume import SAFE_PAUSES
    from .endpoints import resolve_base_url
    directory=Path(directory).absolute()
    value=validate_checkpoint(json.loads((directory/'checkpoint.json').read_text()))
    if (value.get('status')!='paused'
            or value.get('reason') not in SAFE_PAUSES):
        raise ValueError('Paused run requires inspection rather than automatic Resume')
    saved=value.get('session')
    if not isinstance(saved,dict) or saved.get('pending'):
        raise ValueError('Paused run has unresolved execution')
    if settings(options)!=saved.get('options'):raise ValueError('Resume requires the same presentation settings')
    if saved.get('model')!=model or saved.get('base_url')!=resolve_base_url(base_url):
        raise ValueError('Resume requires the same model and API endpoint')
    worker=dict(workspace=str(executor.workspace),state_dir=str(executor.state_dir),worker_user=executor.worker_user)
    if saved.get('worker')!=worker:raise ValueError('Resume requires the same worker identity and paths')
    config = None
    with (directory/'events.jsonl').open(encoding='utf-8') as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            if not isinstance(event, dict):
                raise ValueError('Recovery journal event must be a JSON object')
            if event.get('event') == 'configuration':
                config = event
    if not config or config.get('local')!=local:raise ValueError('Resume requires the same execution mode')
    state=executor.call('read_state')
    if saved.get('invocation')!=directory.name and config.get('resume_source') is None:
        raise ContextConflict('Paused run belongs to another invocation')
    if saved.get('bound')!=source_identity(state):raise ContextConflict('Graph changed after pause')
    validate_context(saved['context'],state)
    if not isinstance(value.get('instructions'),str):raise ValueError('Missing saved instructions')
    return {**value,'source':str(directory),'input_revision':config.get('input_revision')}
