"""Shared classification of recorded failures, independent of presentation."""
from collections import Counter

KINDS = ('rejected_responses', 'command_failures', 'api_failures')


def validate_filter(value):
    if value is not None and value not in KINDS:
        raise ValueError('failure must be one of: ' + ', '.join(KINDS))
    return value


class FailureClassifier:
    """One journal, in order. Receipts are evidence, not additional failures."""
    def __init__(self):
        self.counts = Counter({key: 0 for key in KINDS})
        self.seen = set()
        self.calls = {}
        self.batches = {}
        self.attempt = None
        self.index = 0
        self.unclassified = 0
        self.outcome = None

    def observe(self, event):
        self.index += 1
        kind = event.get('event')
        if kind in ('paused','stopped','interrupted'):
            self.outcome = {key:event[key] for key in ('event','reason','calls','cycle','time') if key in event}
        if kind in ('api_request', 'api_requested', 'api_response'):
            if event.get('call') is not None:
                self.attempt = ('api', event.get('cycle'), event['call'])
            elif kind != 'api_response' or self.attempt is None:
                self.attempt = ('event', self.index)
        if kind == 'api_response':
            response = event.get('response') or {}
            if isinstance(response, dict):
                output=response.get('output')
                for item in output if isinstance(output,list) else []:
                    if isinstance(item, dict) and isinstance(item.get('call_id'),str) and item.get('type') in ('custom_tool_call', 'function_call'):
                        self.batches[item.get('call_id')] = self.attempt
                if response.get('status') in ('failed', 'incomplete', 'cancelled'):
                    return self.record('api_failures', self.attempt)
        if kind == 'tool_requested' and isinstance(event.get('tool'), dict):
            tool = event['tool']
            self.calls[(event.get('cycle'), tool.get('call_id'))] = tool.get('name')
        if kind in ('proposal_rejected', 'protocol_error'):
            if kind=='protocol_error' and ('api_failures',self.attempt) in self.seen:
                return None  # An incomplete API response is one API failure, not another rejection.
            key = self.attempt or event.get('execution') or ('event', self.index)
            identifiers=event.get('call_ids')
            for identifier in identifiers if isinstance(identifiers,list) else []:
                if isinstance(identifier,str):self.batches[identifier] = key
            return self.record('rejected_responses', key)
        if kind == 'api_error':
            key = ('api', event.get('cycle'), event['call']) if event.get('call') is not None else (self.attempt or ('event', self.index))
            return self.record('api_failures', key)
        if kind == 'tool_result' and isinstance(event.get('result'), dict):
            result = event['result']
            identifier = event.get('call_id')
            tool = self.calls.get((event.get('cycle'), identifier))
            key = (event.get('cycle'), identifier) if identifier else ('event', self.index)
            error = result.get('error', '')
            # A receipt may be available without its corresponding rejection event.
            # An unrequested call with an error string was rejected before dispatch.
            if result.get('ok') is False and isinstance(error, str) and error and (
                    error.startswith('NOT EXECUTED') or (tool is None and not result.get('error_type'))):
                return self.record('rejected_responses', self.batches.get(identifier) or self.attempt or key)
            body = result.get('result')
            body = body if isinstance(body, dict) else {}
            if result.get('ok') is False or body.get('timed_out') is True or (
                    type(body.get('returncode')) is int and body['returncode'] != 0):
                return self.record('command_failures', key)
        return None

    def record(self, kind, key):
        identity = (kind, key)
        if identity not in self.seen:
            self.counts[kind] += 1
            self.seen.add(identity)
        return kind

    def summary(self):
        return dict(counts=dict(self.counts), complete=self.unclassified == 0,
                    unclassified_entries=self.unclassified, scope='complete_committed_journal')
