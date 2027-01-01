"""Preserve provider call envelopes and Host-recorded origins of ordinary text."""
import copy
from .message_layout import validate_context


def graph_messages(state, context, options):
    validate_context(context, state)
    if options['message_layout'] == 'document' or options['consolidation_roles'] == 'reset':
        return [dict(role='user', content=[dict(type='input_text', text=state['graph'])], _origin='seed')]
    result=[];start=0
    for span in context['spans']:
        item=dict(role='assistant' if span['origin']=='model' else 'user', _origin=span['origin'], content=[dict(type='input_text',text=state['graph'][start:span['end']])])
        if span.get('phase'):item['phase']=span['phase']
        result.append(item);start=span['end']
    return result


def present(history, options):
    result=[]
    for raw in history:
        item=copy.deepcopy(raw)
        if item.get('type') not in (None,'message'):
            result.append(item);continue
        origin=item.pop('_origin', 'model' if item.get('role')=='assistant' else 'host')
        role='user';layout=options['message_layout']
        if layout=='assistant_user' and origin=='model':role='assistant'
        if layout=='user_assistant' and (origin=='host' or (origin=='human' and options['external_input_role']=='mapped')):role='assistant'
        text=''.join(p['text'] for p in item['content'])
        if options['authorship_labels']=='explicit':text='# Authorship: '+origin+'\n'+text
        converted=dict(role=role,content=[dict(type='input_text',text=text)])
        if role=='assistant' and origin=='model' and item.get('phase'):converted['phase']=item['phase']
        result.append(converted)
    return result
