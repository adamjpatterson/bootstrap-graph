"""Parse editable Turtle source while retaining comment spans."""
from dataclasses import dataclass
import re

from rdflib import URIRef
from rdflib.plugins.parsers.notation3 import RDFSink, SinkParser

from .graph_presentation import OrderedGraph

DEFAULT_BASE = 'https://bootstrap.invalid/'



@dataclass(frozen=True)
class Comment:
    start: int
    end: int
    text: str


class _CommentParser(SinkParser):
    """Small adapter over RDFLib 7.x; grammar and string handling stay in RDFLib."""

    def __init__(self, graph, base):
        super().__init__(RDFSink(graph), baseURI=base, turtle=True)
        self.comments = {}

    def skipSpace(self, text, index):
        end = super().skipSpace(text, index)
        stop = len(text) if end < 0 else end
        # skipSpace has already established this span is whitespace/comments,
        # rather than string, IRI or escaped prefixed-name content.
        for match in re.finditer(r'#[^\r\n]*(?:\r\n|\r|\n|$)', text[index:stop]):
            start = index + match.start()
            self.comments[start] = Comment(start, index + match.end(), match.group().rstrip('\r\n'))
        return end


@dataclass
class Parsed:
    graph: OrderedGraph
    comments: list[Comment]
    bindings: dict
    base: str

    def preamble(self):
        declarations = f'@base {URIRef(self.base).n3()} .\n'
        return declarations + ''.join(f'@prefix {key}: {URIRef(value).n3()} .\n'
                                      for key, value in self.bindings.items())


def parse_source(text, base=DEFAULT_BASE):
    if not isinstance(text, str) or '\x00' in text:
        raise ValueError('Expected NUL-free Turtle text')
    graph = OrderedGraph()
    parser = _CommentParser(graph, base or DEFAULT_BASE)
    try:
        parser.loadBuf(text)
    except Exception as error:
        raise ValueError(f'Invalid Turtle source: {type(error).__name__}: {error}') from error
    bindings = dict(parser._bindings)
    for prefix, namespace in bindings.items():
        graph.bind(prefix, namespace, replace=True)
    return Parsed(graph, sorted(parser.comments.values(), key=lambda c: c.start),
                  bindings, str(parser._baseURI))


def append_source(source, fragment):
    """Keep every earlier source character, including a final comment without LF."""
    if not isinstance(fragment, str):
        raise ValueError('Expected a Turtle fragment')
    return source + ('\n' if source and not source.endswith('\n') else '') + fragment + (
        '\n' if fragment and not fragment.endswith('\n') else '')
