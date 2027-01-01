"""Responses API transport. Parsing and execution stay in the Host."""
import copy
import json
from pathlib import Path

CUSTOM_TOOLS = {
    'shell': 'shell.md',
    'edit_graph': 'edit_graph.md',
    'send_message': 'send_message.md',
    'request_message': 'request_message.md',
}
CONTROL_TOOLS = {
    'consolidate': 'consolidate.md',
    'stop': 'stop.md',
    'wait': 'wait.md',
}
DESCRIPTION_DIRECTORY = Path(__file__).with_name('templates') / 'tools'


def description(name, filename):
    """Read only the registered package file, without working-directory overrides."""
    path = DESCRIPTION_DIRECTORY / filename
    try:
        text = path.read_text(encoding='utf-8').removesuffix('\n')
    except (OSError, UnicodeError) as error:
        raise ValueError(f'Cannot load tool description for {name}: {filename} ({type(error).__name__})') from error
    if not text.strip() or '\x00' in text:
        raise ValueError(f'Tool description for {name} must be nonempty NUL-free text: {filename}')
    return text


def tools():
    """Assemble the fixed API interface with its model-facing Markdown descriptions."""
    result = [dict(type='custom', name=name, description=description(name, filename), format={'type': 'text'})
              for name, filename in CUSTOM_TOOLS.items()]
    result += [dict(type='function', name=name, description=description(name, filename), strict=True,
                   parameters=dict(type='object', properties={}, required=[], additionalProperties=False))
               for name, filename in CONTROL_TOOLS.items()]
    return result


def message_text(item):
    return ''.join(part['text'] for part in item['content'])


class ResponsesAdapter:
    """Keep provider IDs, public phases and opaque continuation items unchanged."""
    def __init__(self, model):
        self.model = model
        self._tools = tools()

    def tool_definitions(self):
        """Return a copy of the definitions fixed when this adapter was created."""
        return copy.deepcopy(self._tools)

    def prepare_request(self, instructions, history, max_output_tokens, options=None):
        from .conversation import present
        from .message_layout import settings
        self.validate_history(history)
        return self.model.prepare_request(instructions, present(history, settings(options)),
                                          self.tool_definitions(), max_output_tokens)

    def respond_request(self, request):
        return self.model.respond_request(request)

    @staticmethod
    def validate_history(history):
        if (not isinstance(history, list) or not history or not isinstance(history[0], dict)
                or history[0].get('role') != 'user' or history[0].get('type') not in (None, 'message')):
            raise ValueError('Conversation history requires a user graph seed')
        opened, seen = {}, set()
        for item in history:
            if not isinstance(item, dict):
                raise ValueError('Invalid conversation item')
            kind = item.get('type')
            if kind in ('custom_tool_call', 'function_call'):
                identifier = item.get('call_id')
                if not isinstance(identifier, str) or not identifier or identifier in seen:
                    raise ValueError('Conversation history repeats a call ID')
                field = 'input' if kind == 'custom_tool_call' else 'arguments'
                if not isinstance(item.get('name'), str) or not isinstance(item.get(field), str):
                    raise ValueError('Invalid conversation tool call')
                opened[identifier] = kind + '_output'
                seen.add(identifier)
            elif kind in ('custom_tool_call_output', 'function_call_output'):
                if opened.get(item.get('call_id')) != kind or not isinstance(item.get('output'), str):
                    raise ValueError('Unpaired or mismatched tool result')
                del opened[item['call_id']]
            elif kind == 'reasoning':
                continue  # Opaque provider continuation data, not interpreted.
            elif kind in (None, 'message'):
                if item.get('role') not in ('assistant', 'user') or not isinstance(item.get('content'), list):
                    raise ValueError('Invalid conversation message')
                if not item['content'] or any(not isinstance(part, dict)
                        or part.get('type') not in ('input_text', 'output_text')
                        or not isinstance(part.get('text'), str) for part in item['content']):
                    raise ValueError('Invalid conversation message text')
                if '_origin' in item and item['_origin'] not in ('seed', 'model', 'host', 'human'):
                    raise ValueError('Invalid conversation message origin')
                if item.get('phase') not in (None, 'commentary', 'final_answer') or (item.get('phase') and item['role'] != 'assistant'):
                    raise ValueError('Invalid history phase')
            else:
                raise ValueError('Unsupported conversation item')
        if opened:
            raise ValueError('Unresolved tool call cannot be sent as completed history')

    @staticmethod
    def output_items(response, known_ids):
        if response.get('status') != 'completed':
            raise ValueError('Incomplete provider response; no execution permitted')
        items = response.get('output')
        if not isinstance(items, list) or not items:
            raise ValueError('Expected provider output items')
        calls, public = [], []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError('Invalid output item')
            kind = item.get('type')
            if kind in ('custom_tool_call', 'function_call'):
                identifier = item.get('call_id')
                field = 'input' if kind == 'custom_tool_call' else 'arguments'
                if (not isinstance(identifier, str) or not identifier or len(identifier) > 256
                        or identifier in known_ids or any(c['call_id'] == identifier for c in calls)
                        or not isinstance(item.get('name'), str) or not isinstance(item.get(field), str)
                        or item.get('status') not in (None, 'completed')):
                    raise ValueError('Invalid, reused or duplicate provider call identity')
                calls.append(item)
            elif kind == 'message':
                if (item.get('role') != 'assistant' or item.get('phase') not in (None, 'commentary', 'final_answer')
                        or item.get('status') not in (None, 'completed') or not isinstance(item.get('content'), list)):
                    raise ValueError('Invalid public assistant message')
                if any(not isinstance(c, dict) or c.get('type') != 'output_text' or not isinstance(c.get('text'), str)
                       for c in item['content']):
                    raise ValueError('Unsupported public message content')
                public.append(message_text(item))
            elif kind != 'reasoning':
                raise ValueError('Unsupported provider output item')
        error = None
        if len(calls) > 1:
            error = 'Submit at most one registered tool call per response; none of this batch executed.'
        elif not calls and not any(text.strip() for text in public):
            error = 'Add Turtle assertions or select a registered tool.'
        elif calls:
            call = calls[0]
            if call['type'] == 'custom_tool_call' and call['name'] not in CUSTOM_TOOLS:
                error = 'Unknown free-form tool; use only the registered tools.'
            elif call['type'] == 'function_call':
                if call['name'] not in CONTROL_TOOLS:
                    error = 'Unknown lifecycle tool.'
                else:
                    try:
                        args = json.loads(call['arguments'])
                    except ValueError:
                        args = None
                    if not isinstance(args, dict) or args:
                        error = 'Lifecycle tools accept exactly an empty argument object.'
        return copy.deepcopy(items), copy.deepcopy(calls), error

    @staticmethod
    def result(call, outcome):
        return dict(type=call['type']+'_output', call_id=call['call_id'],
                    output=json.dumps(outcome, ensure_ascii=False))
