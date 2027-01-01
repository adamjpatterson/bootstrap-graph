"""Bounded API execution with fresh graph context and revision receipts."""
import copy
import json
import math
import os
import random
import time
from dataclasses import dataclass
from pathlib import Path

from .endpoints import resolve_base_url
from .retries import RetryPolicy
from .human import ask_human
from .messaging import message_id, message_text, valid_id
from .instance import PROTOCOL
from .recovery import CHECKPOINT_FORMAT, validate_publication


@dataclass
class Limits:
    max_cycles: int = 1
    max_calls: int = 20
    max_calls_per_cycle: int = 12
    min_call_interval: float = 0.0
    max_output_tokens: int = 4096
    max_input_bytes: int = 1000000
    consolidation_input_ratio: float = 0.8
    human_timeout: float = 0.0

    def validate(self):
        for name in ("max_cycles", "max_calls", "max_calls_per_cycle", "max_output_tokens", "max_input_bytes"):
            value = getattr(self, name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        for name in ("min_call_interval", "human_timeout"):
            value = getattr(self, name)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be nonnegative")
        ratio = self.consolidation_input_ratio
        if not isinstance(ratio, (int, float)) or isinstance(ratio, bool) or not math.isfinite(ratio) or not 0 < ratio < 1:
            raise ValueError('consolidation_input_ratio must be between 0 and 1, exclusive')
        return self


class Journal:
    def __init__(self, directory, observer=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.path = self.directory / "events.jsonl"
        self.observer = observer

    @classmethod
    def reopen(cls, directory):
        """Publish saved bookkeeping to its original journal, without UI callbacks."""
        directory = Path(directory)
        if not directory.is_dir() or not (directory/'events.jsonl').is_file():
            raise ValueError('Recovery journal is missing; preserve the saved publication for inspection')
        journal = cls.__new__(cls)
        journal.directory, journal.path, journal.observer = directory, directory/'events.jsonl', None
        return journal

    def publication(self, ticket, events):
        """Prepare stable event identities before committing the completed session."""
        if not events:
            return None
        value = dict(ticket=ticket, record=str(self.directory.absolute()),
                     offset=self.path.stat().st_size if self.path.exists() else 0,
                     events=[dict(time=time.time(), **event, event_id=ticket + ':' + str(index))
                             for index, event in enumerate(events)])
        return validate_publication(value)

    def publish(self, publication, fault=lambda stage: None):
        """Append missing saved events once; conflicting or partial evidence is refused."""
        validate_publication(publication)
        if Path(publication['record']) != self.directory.absolute():
            raise ValueError('Recovery publication belongs to another journal')
        expected = {event['event_id']: event for event in publication['events']}
        seen = set()
        with self.path.open('a+b') as stream:
            end = stream.tell()
            offset = publication['offset']
            if offset > end:
                raise ValueError('Recovery journal was truncated; saved publication was not changed')
            if offset:
                stream.seek(offset - 1)
                if stream.read(1) != b'\n':
                    raise ValueError('Recovery publication offset is not a journal boundary')
            stream.seek(offset)
            for raw in stream:
                if not raw.endswith(b'\n'):
                    raise ValueError('Recovery journal has a partial event; inspect it before continuing')
                try:
                    event = json.loads(raw)
                except (ValueError, UnicodeError) as error:
                    raise ValueError('Recovery journal contains invalid JSON') from error
                if not isinstance(event, dict):
                    raise ValueError('Recovery journal event must be a JSON object')
                identifier = event.get('event_id')
                if not isinstance(identifier, str) or identifier not in expected:
                    continue
                if event != expected[identifier] or identifier in seen:
                    raise ValueError('Recovery journal event identity or content disagrees')
                seen.add(identifier)
            for event in publication['events']:
                if event['event_id'] in seen:
                    continue
                stream.write((json.dumps(event, ensure_ascii=False) + '\n').encode('utf-8'))
                stream.flush()
                os.fsync(stream.fileno())
                if self.observer is not None:
                    self.observer(copy.deepcopy(event))
                fault('journal_event_saved')
            # A previous process may have written a complete event but exited
            # before fsync. Establish durability even when every ID was present.
            stream.flush()
            os.fsync(stream.fileno())
        descriptor = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def event(self, kind, *, durable=False, **data):
        event = {"time": time.time(), "event": kind, **data}
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
            if durable:
                os.fsync(stream.fileno())
        if self.observer is not None:
            self.observer(copy.deepcopy(event))

    def start(self, instance_home, resume_source=None):
        from .worker import atomic_json
        self.record = {"invocation_id": self.directory.name,
                       "instance_home": str(Path(instance_home).absolute()),
                       "created_at": time.time(), "status": "running",
                       "resume_source": str(Path(resume_source).absolute()) if resume_source else None}
        atomic_json(self.directory / "record.json", self.record)

    def finish(self, status):
        from .worker import atomic_json
        self.record = {**self.record, "status": status, "finished_at": time.time()}
        atomic_json(self.directory / "record.json", self.record)

    def checkpoint(self, **data):
        from .worker import atomic_json
        atomic_json(self.directory / "checkpoint.json", {**data, "state_format": CHECKPOINT_FORMAT, "execution_policy": data.get("execution_policy", PROTOCOL)})


class OpenAIModel:
    def __init__(self, model, api_key, reasoning_effort=None, base_url=None, *, temperature=None, top_p=None):
        from .sampling import sampling_parameters
        self.sampling_parameters = sampling_parameters({name: value for name, value in
            {'temperature': temperature, 'top_p': top_p}.items() if value is not None})
        from openai import OpenAI
        # No hidden retries: every billable attempt passes through Runtime.
        self.base_url = resolve_base_url(base_url)
        self.client = OpenAI(api_key=api_key, base_url=self.base_url, max_retries=0, timeout=120)
        self.model = model
        self.reasoning_effort = reasoning_effort

    def prepare_request(self, instructions, messages, tools, max_output_tokens):
        """Copy the adapter's complete API history without rewriting its items."""
        if not isinstance(instructions, str) or not isinstance(messages, list):
            raise ValueError('Expected instructions and a list of API history items')
        request = {
            "model": self.model,
            "input": [dict(role='developer', content=[dict(type='input_text', text=instructions)])]
                     + copy.deepcopy(messages),
            "tools": copy.deepcopy(tools),
            "parallel_tool_calls": False, "store": False,
            "include": ["reasoning.encrypted_content"],
            "max_output_tokens": max_output_tokens,
        }
        if self.reasoning_effort:
            request["reasoning"] = {"effort": self.reasoning_effort}
        request.update(getattr(self, 'sampling_parameters', {}))
        return request

    def respond_request(self, request):
        response = self.client.responses.create(**request)
        return response.model_dump(mode="json", exclude_none=True)


class RuntimeServices:
    def __init__(self, model, executor, instructions, journal, limits=None,
                 human=ask_human, clock=time.monotonic, sleep=time.sleep, emit=print, instance_home=None,
                 retry_policy=None, random_value=random.random, wall_clock=time.time,
                 inbox=None, should_stop=None, request=None, send=None):
        self.inbox = inbox or (lambda: [])
        self.should_stop = should_stop or (lambda: False)
        self.model = model
        self.executor = executor
        if hasattr(executor, "invocation_id"):
            executor.invocation_id = journal.directory.name
        self.instructions = instructions
        self.journal = journal
        self.limits = (limits or Limits()).validate()
        self.retry_policy = (retry_policy or RetryPolicy()).validate()
        self.random_value = random_value
        self.wall_clock = wall_clock
        self.human = human
        self.request = request or (lambda text, timeout, identifier: self.human(text, timeout))
        self.send = emit if send is None else send
        self.clock = clock
        self.sleep = sleep
        self.emit = emit
        self.instance_home = str(Path(instance_home).absolute()) if instance_home is not None else None
        self.last_call = None
        self.calls = 0

    def send_message(self, text, cycle, call_id):
        text = message_text(text)
        identifier = message_id()
        # Acceptance is durable before display. A later uncertain crash is not replayed.
        self.journal.event("message_sent", durable=True, cycle=cycle, source_call_id=call_id,
                           message_id=identifier, message=text, reply_to=None)
        try:
            self.send(text)
        except (OSError, ValueError):
            self.journal.event("message_output_unavailable", message_id=identifier)
        return {"status": "accepted", "message_id": identifier, "reply_to": None}

    def request_message(self, text, cycle, call_id):
        text = message_text(text)
        identifier = message_id()
        self.journal.event("human_request", durable=True, cycle=cycle,
                           source_call_id=call_id, request_id=identifier, message=text)
        returned = self.request(text, self.limits.human_timeout, identifier)
        status = returned.get("status")
        if status not in ("answered", "timeout", "unavailable"):
            raise ValueError("Human request returned an invalid status")
        answer = message_text(returned.get("answer"), allow_empty=True) if status == "answered" else None
        human_id = (returned.get("message_id") or message_id()) if status == "answered" else None
        if human_id is not None:
            if not valid_id(human_id):
                raise ValueError("Human request returned an invalid message ID")
            self.journal.event("human_reply_received", durable=True, cycle=cycle,
                               request_id=identifier, message_id=human_id, answer=answer)
        return {"status": status, "answer": answer, "request_id": identifier, "message_id": human_id}
