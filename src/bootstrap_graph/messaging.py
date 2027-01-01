"""Human-message payloads; these do not become persistent graph state."""
import re
import uuid

MAX_MESSAGE_BYTES = 64000


def message_id():
    return uuid.uuid4().hex


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[a-f0-9]{32}', value) is not None


def message_text(value, allow_empty=False):
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise ValueError('Message must be nonempty text')
    if len(value.encode('utf-8')) > MAX_MESSAGE_BYTES:
        raise ValueError('Message exceeds 64 KB')
    return value
