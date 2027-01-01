"""Insertion-ordered RDF parsing; source spelling is maintained separately."""
from rdflib import Graph

class OrderedGraph(Graph):

    def __init__(self):
        super().__init__(bind_namespaces='none')
        self.order = []
        self.seen = set()

    def add(self, triple):
        if triple not in self.seen:
            self.order.append(triple)
            self.seen.add(triple)
        return super().add(triple)

    def addN(self, quads):
        for s, p, o, context in quads:
            if context is self or getattr(context, 'identifier', None) == self.identifier:
                self.add((s, p, o))
        return self
