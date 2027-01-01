"""Prepare Turtle additions and an optional graph maintenance call."""
from dataclasses import dataclass
import copy
from .message_layout import seed_context
from rdflib import BNode
from bootstrap_graph.graph_source import parse_source, append_source
from bootstrap_graph.source_edit import consolidate_source
from bootstrap_graph.worker import validate
from .provider_tools import message_text


@dataclass(frozen=True)
class GraphProposal:
    source: str
    directive: str
    pruned: int
    spans: list


def prepare_graph(state, items, call):
    prior = parse_source(state['graph'], state.get('base_iri'))
    source = state['graph']
    spans = copy.deepcopy(state.get('_context', seed_context(state))['spans'])
    added = set()
    removal_scope = None
    for item in items:
        if item.get('type') == 'message':
            fragment = message_text(item)
            if not fragment.strip():
                continue
            scope = parse_source(source, prior.base)
            single = parse_source(scope.preamble() + fragment, scope.base)
            source = append_source(source, fragment)
            spans.append(dict(origin='model', end=len(source), **({'phase':item['phase']} if item.get('phase') else {})))
            parse_source(source, prior.base)  # Each message completes its syntax.
            added.update(single.graph)
        elif call and item.get('call_id') == call['call_id']:
            removal_scope = parse_source(source, prior.base)
    directive = call['name'] if call and call['name'] in ('consolidate', 'stop', 'wait') else 'append'
    removed = []
    if call and call['name'] == 'edit_graph':
        if not call['input'].strip():
            raise ValueError('edit_graph requires exact existing assertions to remove; emit additions in ordinary messages')
        parsed = parse_source(removal_scope.preamble() + call['input'], removal_scope.base)
        removed = list(parsed.graph)
        if not removed:
            raise ValueError('edit_graph requires exact existing assertions to remove')
        if any(isinstance(term, BNode) for triple in removed for term in triple):
            raise ValueError('Anonymous-node removal is unsupported')
        if any(triple not in prior.graph for triple in removed):
            raise ValueError('A removal triple is absent; no changes applied')
        if any(triple in added for triple in removed):
            raise ValueError('The same assertion cannot be added and removed')
    if removed or directive == 'consolidate':
        source, spans = consolidate_source(source, removed, base=prior.base, spans=spans, strip_comments=directive == 'consolidate')
    validate(dict(graph=source, base_iri=state.get('base_iri')))
    return GraphProposal(source, directive, len(removed), spans)
