"""Bounded Activity summaries derived from the authoritative append-only journal."""
from collections import deque
import hashlib
import json
from pathlib import Path
import threading
from .failures import FailureClassifier, KINDS, validate_filter

PAGE_SIZE = 500
DETAIL_LIMIT = 16 * 1024 * 1024


def preview(event):
    """Keep live snapshots small; complete payloads remain in events.jsonl."""
    result = {}
    for key in ('time', 'event', 'cycle', 'call', 'call_id', 'revision', 'reason',
                'calls', 'input_bytes', 'sequence', 'message_id', 'reply_to',
                'summary', 'warning', 'text', 'status_code', 'error_code',
                'error_type', 'error_message'):
        value = event.get(key)
        if isinstance(value, (int, float, bool)) or value is None:
            if key in event:
                result[key] = value
        elif isinstance(value, str):
            result[key] = value[:320]
    for key, fields in (('tool', ('name', 'call_id')), ('request', ('model',)),
                        ('response', ('status',)), ('result', ('ok',))):
        value = event.get(key)
        if isinstance(value, dict):
            result[key] = {name: value[name][:160] if isinstance(value[name], str) else value[name]
                           for name in fields if isinstance(value.get(name), (str, int, float, bool))}
    usage = event.get('response', {}).get('usage') if isinstance(event.get('response'), dict) else None
    if isinstance(usage, dict) and isinstance(usage.get('total_tokens'), (int, float)):
        result['response']['usage'] = {'total_tokens': usage['total_tokens']}
    return result


class ActivityReader:
    """Cache the latest summaries for one journal; historical pages are scanned.

    Index state is disposable, never recovery authority. Incomplete trailing
    lines are retried. Payload memory is bounded by one event plus capped previews per filter.
    Small call-identity metadata is retained for failure correlation/deduplication.
    """
    def __init__(self):
        self.path = None
        self.identity = None
        self.position = 0
        self.modified = None
        self.rows = deque(maxlen=PAGE_SIZE)
        self.classifier = FailureClassifier()
        self.failure_rows = {key: deque(maxlen=PAGE_SIZE) for key in KINDS}
        self.row_totals = {key: 0 for key in (None, *KINDS)}
        self.lock = threading.Lock()

    def page(self, path, before=None, failure=None):
        # Serialize the disposable cache without holding the panel's control lock.
        with self.lock:
            return self._page(path, before, validate_filter(failure))

    def _page(self, path, before=None, failure=None):
        path = Path(path)
        stat = path.stat()
        identity = (stat.st_dev, stat.st_ino)
        if before is not None and (type(before) is not int or not 0 <= before <= stat.st_size):
            raise ValueError('Invalid Activity page offset')
        if (path != self.path or identity != self.identity or stat.st_size < self.position or
                (stat.st_size == self.position and self.modified != stat.st_mtime_ns)):
            self.rows.clear()
            self.position = 0
            self.classifier = FailureClassifier()
            self.failure_rows = {key: deque(maxlen=PAGE_SIZE) for key in KINDS}
            self.row_totals = {key: 0 for key in (None, *KINDS)}
        self.path, self.identity, self.modified = path, identity, stat.st_mtime_ns
        if self.position < stat.st_size:
            def remember(row):
                self.row_totals[None] += 1
                category = row.get('failure_kind')
                if category:
                    self.failure_rows[category].append(row)
                    self.row_totals[category] += 1
            with path.open('rb') as stream:
                stream.seek(self.position)
                added, self.position, _ = self.scan(stream, stat.st_size, classifier=self.classifier, on_row=remember)
            self.rows.extend(added)
        if before is not None:
            with path.open('rb') as stream:
                if before:
                    stream.seek(before - 1)
                    if stream.read(1) != b'\n':
                        raise ValueError('Activity page offset must follow a complete event')
                stream.seek(0)
                rows, _, matching = self.scan(stream, before, failure=failure)
        else:
            rows = self.rows if failure is None else self.failure_rows[failure]
            matching = self.row_totals[failure]
        rows = list(rows)
        earlier = rows[0]['detail']['offset'] if rows else 0
        has_older = matching > len(rows)
        return {'events': rows, 'before': earlier if has_older else None,
                'has_older': has_older, 'limit': PAGE_SIZE,
                'failure': failure, 'failures': self.classifier.summary(), 'outcome': self.classifier.outcome}

    @staticmethod
    def scan(stream, end, *, classifier=None, failure=None, on_row=None):
        rows = deque(maxlen=PAGE_SIZE)
        classifier = classifier or FailureClassifier()
        matching = 0
        position = stream.tell()
        while position < end:
            raw = stream.readline(min(DETAIL_LIMIT + 1, end - position))
            if not raw:
                break
            length = len(raw)
            digest = hashlib.sha256(raw)
            oversized = length > DETAIL_LIMIT
            complete = raw.endswith(b'\n')
            if not complete and length >= DETAIL_LIMIT:
                oversized = True
                while stream.tell() < end:
                    chunk = stream.readline(min(65536, end - stream.tell()))
                    digest.update(chunk); length += len(chunk)
                    if chunk.endswith(b'\n'):
                        complete = True
                        break
            if not complete:
                break
            if oversized:
                classifier.unclassified += 1
                item = {'event': 'journal_entry', 'summary': 'Large event; use CLI inspection for its payload.'}
            else:
                try:
                    event = json.loads(raw)
                    if not isinstance(event, dict) or not isinstance(event.get('event'),str):
                        raise ValueError('Expected a journal event object')
                    category = classifier.observe(event)
                    item = preview(event)
                    if category:item['failure_kind'] = category
                except (UnicodeError, ValueError):
                    classifier.unclassified += 1
                    item = {'event': 'journal_error', 'summary': 'Malformed journal entry; inspect the saved journal.'}
            item['detail'] = {'offset': position, 'length': length, 'sha256': digest.hexdigest(),
                              'available': not oversized}
            if on_row:on_row(item)
            if failure is None or item.get('failure_kind') == failure:
                rows.append(item)
                matching += 1
            position += length
        return rows, position, matching


def event_detail(path, offset, length, expected_digest):
    if (type(offset) is not int or offset < 0 or type(length) is not int or
            not 0 < length <= DETAIL_LIMIT):
        raise ValueError('Invalid event detail range; use CLI inspection for large events')
    with Path(path).open('rb') as stream:
        if offset:
            stream.seek(offset - 1)
            if stream.read(1) != b'\n':
                raise ValueError('Event detail must start at a journal line')
        stream.seek(offset)
        raw = stream.read(length)
    if len(raw) != length or not raw.endswith(b'\n') or hashlib.sha256(raw).hexdigest() != expected_digest:
        raise ValueError('Saved event changed; reload Activity')
    event = json.loads(raw)
    if not isinstance(event, dict):
        raise ValueError('Malformed journal event')
    return event
