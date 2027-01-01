"""Local Turtle source edits; RDFLib defines syntax and verifies graph meaning.

Ordinary appends never call this module. Consolidation removes real comments and
requested assertions while leaving unaffected source and message boundaries alone.
"""
from dataclasses import dataclass
from rdflib import BNode, URIRef
from rdflib.compare import isomorphic

from .graph_presentation import OrderedGraph
from .graph_source import _CommentParser, parse_source, DEFAULT_BASE


class _Statements(OrderedGraph):
    def __init__(self):
        super().__init__()
        self.active = []

    def add(self, triple):
        self.active.append(triple)  # Include duplicate source occurrences.
        return super().add(triple)


@dataclass
class _Statement:
    start: int
    end: int
    triples: list


class _SourceParser(_CommentParser):
    def __init__(self, graph, base):
        super().__init__(graph, base)
        self.graph = graph
        self.statements = []

    def directiveOrStatement(self, text, start):
        self.graph.active = []
        end = super().directiveOrStatement(text, start)
        if end >= 0:
            self.statements.append(_Statement(start, end, self.graph.active))
        return end


def _apply(source, spans, edits):
    """Apply disjoint edits, retaining each surviving original message separately."""
    pieces, result = [], []
    start = size = index = 0
    for span in spans:
        end = span['end']
        cursor = start
        parts = []
        while index < len(edits) and edits[index][0] < end:
            left, right, replacement = edits[index]
            if right <= start:
                index += 1
                continue
            if replacement and (left < start or right > end):
                raise ValueError('A rewritten statement crosses a message boundary')
            parts.append(source[cursor:max(cursor, left)])
            if replacement:
                parts.append(replacement)
            cursor = min(end, right)
            if right <= end:
                index += 1
            else:
                break  # An empty deletion may span two messages.
        parts.append(source[cursor:end])
        part = ''.join(parts)
        if part.strip():
            pieces.append(part)
            size += len(part)
            result.append({**span, 'end': size})
        start = end
    return pieces, result


def consolidate_source(source, removals, *, base=DEFAULT_BASE, spans=None, strip_comments=True):
    """Return retained source and source-span origins without global regrouping.

    Exact removal deletes every occurrence of an RDF assertion. A partially
    removed abbreviated statement is emitted as independent full-IRI statements;
    declarations and all other statements retain their original spelling/order.
    Blank-node removal remains unsupported, but retained shared nodes and lists
    are preserved, including within a statement that needs local rewriting.
    """
    if not isinstance(source, str) or '\x00' in source:
        raise ValueError('Expected NUL-free Turtle source')
    base = base or DEFAULT_BASE
    graph = _Statements()
    parser = _SourceParser(graph, base)
    try:
        parser.loadBuf(source)
    except Exception as error:
        raise ValueError('Cannot edit invalid Turtle source') from error
    removals = set(removals)
    if any(isinstance(term, BNode) for triple in removals for term in triple):
        raise ValueError('Anonymous-node removal is not supported')
    if any(triple not in graph for triple in removals):
        raise ValueError('A removal triple is absent')
    if spans is None:
        spans = [dict(origin='seed', end=len(source))]
    previous = 0
    for span in spans:
        if (span.get('origin') not in {'seed', 'model', 'host', 'human'} or
                type(span.get('end')) is not int or not previous < span['end'] <= len(source)):
            raise ValueError('Invalid source message boundary')
        previous = span['end']
    if not spans or previous != len(source):
        raise ValueError('Incomplete source message boundaries')

    blanks = {value: label for label, value in parser._anonymousNodes.items()}
    used = set(blanks.values())

    def term(value):
        if isinstance(value, BNode):
            if value not in blanks:
                label = 'retained' + str(len(blanks) + 1)
                while label in used:
                    label += '_'
                blanks[value] = label
                used.add(label)
            return '_:' + blanks[value]
        return value.n3().replace('\x00', r'\u0000').replace('\r', r'\r')

    edits = []
    rewritten = []
    for statement in parser.statements:
        kept = [triple for triple in statement.triples if triple not in removals]
        if len(kept) != len(statement.triples):
            replacement = '\n'.join(' '.join(term(t) for t in triple) + ' .' for triple in kept)
            if not strip_comments:
                comments = ''.join(source[c.start:c.end] + ('\n' if not source[c.start:c.end].endswith('\n') else '')
                                   for c in sorted(parser.comments.values(), key=lambda c:c.start)
                                   if statement.start <= c.start < statement.end)
                replacement = comments + replacement
            edits.append((statement.start, statement.end, replacement))
            rewritten.append((statement.start, statement.end))
    # Comments identified by the RDF parser cannot be confused with # in literals.
    region = 0
    for comment in (sorted(parser.comments.values(), key=lambda c: c.start) if strip_comments else []):
        while region < len(rewritten) and rewritten[region][1] <= comment.start:
            region += 1
        if region < len(rewritten) and rewritten[region][0] <= comment.start < rewritten[region][1]:
            continue
        line_start = source.rfind('\n', 0, comment.start) + 1
        if not source[line_start:comment.start].strip():
            left, right = line_start, comment.end
        else:
            left, right = comment.start, comment.end
            if source[right - 1:right] == '\n':
                right -= 1  # Preserve token separation after inline comments.
        edits.append((left, right, ''))
    edits.sort(key=lambda e: e[0])
    if any(a[1] > b[0] for a, b in zip(edits, edits[1:])):
        raise ValueError('Overlapping Turtle source edits')
    pieces, result = _apply(source, spans, edits)
    # Keep a user seed if all original seed content was explicitly removed.
    if not result or result[0]['origin'] != 'seed':
        preamble = '@base ' + URIRef(base).n3() + ' .\n'
        pieces.insert(0, preamble)
        result = [dict(origin='seed', end=len(preamble))] + [
            {**span, 'end': span['end'] + len(preamble)} for span in result]
    text = ''.join(pieces)
    expected = OrderedGraph()
    for triple in graph:
        if triple not in removals:
            expected.add(triple)
    actual = parse_source(text, base)
    if not isomorphic(expected, actual.graph) or actual.base != str(parser._baseURI):
        raise ValueError('Source editing changed retained graph meaning or base')
    return text, result
