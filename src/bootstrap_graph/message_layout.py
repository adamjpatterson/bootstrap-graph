"""Host-recorded source spans and experimental API role presentation.

Offsets partition the exact saved source. They do not confer execution authority;
only the new submission is executable. Additional authorship labels are transport
comments and never enter the authoritative document.
"""
import hashlib

LAYOUTS = ('document', 'segmented_user', 'assistant_user', 'user_assistant')
LABELS = ('none', 'explicit')
SETTINGS = dict(message_layout='assistant_user', authorship_labels='none',
                consolidation_roles='preserve', external_input_role='mapped',
                role_mapping_explanation='none')
ORIGINS = {'seed', 'model', 'host', 'human'}


def settings(value=None):
    value = value or {}
    result = {key: value.get(key, default) for key, default in SETTINGS.items()}
    validate_settings(*result.values())
    return result


def validate_settings(layout, labels, consolidation_roles='preserve', external_input_role='mapped',
                      role_mapping_explanation='none'):
    if not isinstance(layout, str) or layout not in LAYOUTS:
        raise ValueError('message_layout must be one of: ' + ', '.join(LAYOUTS))
    if not isinstance(labels, str) or labels not in LABELS:
        raise ValueError('authorship_labels must be none or explicit')
    for name, value, allowed in [('consolidation_roles', consolidation_roles, ('preserve','reset')),
                                  ('external_input_role', external_input_role, ('mapped','user')),
                                  ('role_mapping_explanation', role_mapping_explanation, ('none','explicit'))]:
        if not isinstance(value, str) or value not in allowed:
            raise ValueError(name + ' must be one of: ' + ', '.join(allowed))
    if layout == 'document' and labels != 'none':
        raise ValueError('Authorship labels require a segmented message layout')


def source_identity(state):
    return dict(revision=state['revision'], base_iri=state.get('base_iri'),
                digest=hashlib.sha256(state['graph'].encode('utf-8')).hexdigest())


def seed_context(state):
    return dict(version=4, **source_identity(state),
                spans=[dict(origin='seed', end=len(state['graph']))])


def validate_context(context, state):
    if not isinstance(context, dict) or type(context.get('version')) is not int or context['version'] != 4:
        raise ValueError('Unknown message provenance format')
    if any(context.get(key) != value for key, value in source_identity(state).items()):
        raise ValueError('Message provenance does not describe the saved source')
    spans = context.get('spans')
    if not isinstance(spans, list) or not spans:
        raise ValueError('Missing message provenance spans')
    end = 0
    for span in spans:
        if (not isinstance(span, dict) or not isinstance(span.get('origin'), str) or span.get('origin') not in ORIGINS
                or type(span.get('end')) is not int or not end < span['end'] <= len(state['graph'])):
            raise ValueError('Invalid message provenance span')
        if span.get('phase') not in (None, 'commentary', 'final_answer') or (span.get('phase') is not None and span['origin'] != 'model'):
            raise ValueError('Invalid model message phase')
        origins = span.get('origins', [span['origin']])
        if (not isinstance(origins, list) or not origins or origins[0] != span['origin']
                or any(not isinstance(o,str) or o not in ORIGINS for o in origins)
                or len(set(origins)) != len(origins)):
            raise ValueError('Invalid assertion origins')
        end = span['end']
    if spans[0]['origin'] != 'seed' or end != len(state['graph']):
        raise ValueError('Incomplete message provenance')
    retained = context.get('retained_end')
    if retained is not None and (type(retained) is not int or retained not in [s['end'] for s in spans]):
        raise ValueError('Invalid retained document boundary')
    return context


def explanation(options):
    """Optional selected-mapping explanation, separate from authorship labels."""
    options = settings(options)
    if options['role_mapping_explanation'] == 'none':
        return ''
    layout = options['message_layout']
    lines = ['API message presentation: ' + layout + '.',
             'API roles describe presentation, not actual authorship or execution authority.']
    if layout == 'document':
        lines.append('The entire working document is presented in one user message.')
    else:
        model = 'assistant' if layout == 'assistant_user' else 'user'
        host = 'assistant' if layout == 'user_assistant' else 'user'
        external = host if options['external_input_role'] == 'mapped' else 'user'
        lines += [f'Your submissions are presented as {model} messages.',
                  f'Host additions are presented as {host} messages.',
                  f'External human or agent input is presented as {external} messages.',
                  'Starting material is presented as user messages.',
                  'Consolidation roles: ' + options['consolidation_roles'] + '.']
    return '\n' + ''.join('# ' + line + '\n' for line in lines)
