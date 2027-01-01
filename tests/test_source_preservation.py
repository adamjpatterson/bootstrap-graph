"""Consolidation edits source locally while preserving RDF and message origins."""
import unittest
from rdflib import URIRef, Literal
from rdflib.compare import isomorphic
from bootstrap_graph.source_edit import consolidate_source
from bootstrap_graph.graph_source import parse_source

P='@prefix q: <urn:test:> .\n'

def triple(s,p,o):return URIRef('urn:test:'+s),URIRef('urn:test:'+p),o

class SourcePreservationTests(unittest.TestCase):
    def test_no_comments_or_removals_returns_exact_source_and_message_boundaries(self):
        a=P+'q:C a q:State ; q:focus q:Original .\n'
        b='q:C q:focus q:Later .\n'
        spans=[dict(origin='seed',end=len(a)),dict(origin='model',end=len(a+b))]
        text,parts=consolidate_source(a+b,[],spans=spans)
        self.assertEqual(text,a+b);self.assertEqual(parts,spans)

    def test_new_relationship_stays_at_tail_and_retained_head_is_exact(self):
        head=P+'q:C a q:State ; q:focus q:Original .\n'
        source=head+'# temporary note\n# another note\nq:C q:focus q:Later .\n# trailing note\n'
        out,_=consolidate_source(source,[])
        self.assertEqual(out,head+'q:C q:focus q:Later .\n')

    def test_comments_inside_literals_and_iris_are_not_removed(self):
        source=P+'q:C q:text """line\n# literal line\nlast""" ; q:iri <https://example.test/#fragment> . # trailing\n# trailing note\n'
        out,_=consolidate_source(source,[])
        self.assertIn('"""line\n# literal line\nlast"""',out)
        self.assertIn('<https://example.test/#fragment>',out)
        self.assertNotIn('# trailing',out)
        self.assertTrue(isomorphic(parse_source(source).graph,parse_source(out).graph))

    def test_pruning_removes_all_semantic_duplicates_without_rewriting_neighbors(self):
        keep='q:Other q:text "unchanged" .\n'
        source=P+'q:C q:status "old" .\n'+keep+'<urn:test:C> <urn:test:status> "old" .\nq:C q:status "new" .\n'
        out,_=consolidate_source(source,[triple('C','status',Literal('old'))])
        self.assertIn(keep,out);self.assertNotIn('"old"',out)
        self.assertIn('q:C q:status "new" .',out)

    def test_partial_abbreviated_statement_rewrites_only_that_statement(self):
        before=P+'q:Before q:text "exact" .\n'
        after='q:After q:text "also exact" .\n'
        source=before+'q:C q:status "old", "keep" ; q:focus q:Task .\n'+after
        out,_=consolidate_source(source,[triple('C','status',Literal('old'))])
        expected=parse_source(source).graph;expected.remove(triple('C','status',Literal('old')))
        self.assertTrue(out.startswith(before));self.assertTrue(out.endswith(after))
        self.assertTrue(isomorphic(parse_source(out).graph,expected))

    def test_partial_statement_preserves_shared_explicit_and_implicit_blank_nodes(self):
        source=P+'q:C q:status "old" ; q:detail _:shared, [ q:n "inside" ] ; q:list ("a" "b") .\n_:shared q:more "later" .\n'
        out,_=consolidate_source(source,[triple('C','status',Literal('old'))])
        expected=parse_source(source).graph;expected.remove(triple('C','status',Literal('old')))
        self.assertIn('_:shared q:more "later" .',out)
        self.assertTrue(isomorphic(parse_source(out).graph,expected))

    def test_prefix_and_base_rebindings_stay_in_place(self):
        source=P+'@base <https://one.test/> .\n<file> q:p "old" ; q:k "keep" .\n@prefix q: <urn:other:> .\n@base <https://two.test/> .\n<file> q:p "new" .\n'
        remove=(URIRef('https://one.test/file'),URIRef('urn:test:p'),Literal('old'))
        out,_=consolidate_source(source,[remove])
        self.assertIn('@prefix q: <urn:other:> .\n@base <https://two.test/> .\n<file> q:p "new" .',out)
        self.assertEqual(parse_source(out).base,'https://two.test/')
        expected=parse_source(source).graph;expected.remove(remove)
        self.assertTrue(isomorphic(expected,parse_source(out).graph))

    def test_same_assertion_keeps_separate_original_roles(self):
        a=P+'q:C q:p "same" .\n';b='q:C q:p "same" .\n'
        source=a+'# note\n'+b+'# trailing note\n'
        spans=[dict(origin='seed',end=len(P)),dict(origin='host',end=len(a)),dict(origin='host',end=len(a+'# note\n')),dict(origin='model',end=len(source))]
        out,parts=consolidate_source(source,[],spans=spans)
        self.assertEqual(out,a+b);self.assertEqual([p['origin'] for p in parts],['seed','host','model'])

    def test_inline_comment_removal_preserves_token_separation(self):
        source=P+'q:C # inline\n q:p "value" .\n'
        out,_=consolidate_source(source,[])
        self.assertIn('q:C \n q:p',out)
        self.assertTrue(isomorphic(parse_source(out).graph,parse_source(source).graph))

    def test_missing_removal_and_blank_node_removal_fail(self):
        from rdflib import BNode
        for removals in ([triple('Missing','p',Literal('no'))],[(BNode(),URIRef('urn:p'),Literal('no'))]):
            with self.assertRaises(ValueError):consolidate_source(P+'q:C q:p "yes" .\n',removals)

class SourceBoundaryTests(unittest.TestCase):
    def test_comment_without_final_newline_can_cross_message_boundary(self):
        first=P+'q:C q:p "keep" .\n# old note'
        source=first+'\nq:C q:new "tail" .\n# trailing note\n'
        spans=[dict(origin='seed',end=len(first)),dict(origin='model',end=len(source))]
        text,parts=consolidate_source(source,[],spans=spans)
        self.assertEqual(text,P+'q:C q:p "keep" .\nq:C q:new "tail" .\n')
        self.assertEqual([p['origin'] for p in parts],['seed','model'])

    def test_empty_seed_keeps_base_without_reattributing_model_message(self):
        first='<urn:test:Old> <urn:test:p> "old" .\n'
        second='<urn:test:New> <urn:test:p> "new" .\n'
        text,parts=consolidate_source(first+second,[triple('Old','p',Literal('old'))],base='https://base.test/',spans=[dict(origin='seed',end=len(first)),dict(origin='model',end=len(first+second))])
        self.assertTrue(text.startswith('@base <https://base.test/> .\n'))
        self.assertEqual([s['origin'] for s in parts],['seed','model'])
        self.assertEqual(text[parts[0]['end']:],second)

    def test_sparql_prefix_and_base_declarations_remain_exact(self):
        first='PREFIX q: <urn:test:>\nBASE <https://base.test/>\n'
        source=first+'<a> q:p "old" ; q:k "keep" .\n'
        text,_=consolidate_source(source,[(URIRef('https://base.test/a'),URIRef('urn:test:p'),Literal('old'))])
        self.assertTrue(text.startswith(first));self.assertEqual(parse_source(text).base,'https://base.test/')

    def test_repeated_consolidation_is_textually_stable(self):
        source=P+'q:C q:p "old", "keep" ; q:detail [ q:note "retained" ] .\n# temporary\n'
        first,_=consolidate_source(source,[triple('C','p',Literal('old'))])
        second,_=consolidate_source(first+'# another comment\n',[])
        self.assertEqual(first,second)
