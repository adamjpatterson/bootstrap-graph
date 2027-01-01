"""Shared failure counts and filters over complete committed run histories."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from bootstrap_graph.failures import FailureClassifier
from bootstrap_graph.activity import ActivityReader, DETAIL_LIMIT
from bootstrap_graph.records import events, summarize
from bootstrap_graph.cli import main


def fixture():
 return [
  dict(event='api_request',cycle=1,call=1),
  dict(event='api_error',cycle=1,call=1),
  dict(event='api_retry_scheduled',cycle=1,call=1),
  dict(event='api_request',cycle=1,call=2),
  dict(event='api_response',cycle=1,call=2,response=dict(status='completed',output=[dict(type='custom_tool_call',call_id='a'),dict(type='custom_tool_call',call_id='b')])),
  dict(event='proposal_rejected',cycle=1,execution='ticket',call_ids=['a','b']),
  dict(event='tool_result',cycle=1,call_id='a',result=dict(ok=False,error='Submit only one call')),
  dict(event='tool_result',cycle=1,call_id='b',result=dict(ok=False,error='Submit only one call')),
  dict(event='api_request',cycle=1,call=3),
  dict(event='api_response',cycle=1,call=3,response=dict(status='completed')),
  dict(event='tool_requested',cycle=1,tool=dict(name='shell',call_id='shell')),
  dict(event='tool_result',cycle=1,call_id='shell',result=dict(ok=True,result=dict(returncode=1,timed_out=True))),
  dict(event='tool_result',cycle=1,call_id='shell',result=dict(ok=True,result=dict(returncode=1,timed_out=True)),recovered=True),
  dict(event='tool_requested',cycle=1,tool=dict(name='request_message',call_id='question')),
  dict(event='tool_result',cycle=1,call_id='question',result=dict(ok=True,result=dict(status='timeout'))),
  dict(event='paused',cycle=1,reason='api_error',calls=3),
 ]

class FailureTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.home=Path(self.temp.name);self.record=self.home/'records'/'trial';self.record.mkdir(parents=True)
  self.path=self.record/'events.jsonl'
 def write(self,rows):self.path.write_text(''.join(json.dumps(x)+'\n' for x in rows))
 def test_rejections_batches_retries_timeouts_and_duplicate_receipts(self):
  self.write(fixture());s=summarize(dict(path=str(self.record)))
  self.assertEqual(s['failures']['counts'],dict(rejected_responses=1,command_failures=1,api_failures=1))
  self.assertTrue(s['failures']['complete'])
  self.assertEqual(len(list(events(self.record,failure='rejected_responses'))),3)
  self.assertEqual(len(list(events(self.record,failure='api_failures'))),1)
  self.assertEqual(len(list(events(self.record,failure='command_failures',limit=1))),1)
 def test_earlier_execution_error_receipts_group_by_response_without_canonical_event(self):
  self.write([x for x in fixture() if x['event']!='proposal_rejected'])
  self.assertEqual(summarize(dict(path=str(self.record)))['failures']['counts']['rejected_responses'],1)
 def test_full_record_counts_survive_window_pagination_and_incremental_refresh(self):
  self.write(fixture()+[dict(event='fixture',time=i) for i in range(600)])
  reader=ActivityReader();page=reader.page(self.path)
  self.assertEqual(len(page['events']),500)
  self.assertEqual(page['failures'],summarize(dict(path=str(self.record)))['failures'])
  filtered=reader.page(self.path,failure='command_failures')
  self.assertEqual(len(filtered['events']),2);self.assertFalse(filtered['has_older'])
  with self.path.open('a') as f:f.write(json.dumps(dict(event='api_error',cycle=2,call=1))+'\n')
  self.assertEqual(reader.page(self.path,failure='rejected_responses')['failures']['counts']['api_failures'],2)
  self.assertEqual(reader.page(self.path)['failures']['counts']['api_failures'],2)
 def test_filtered_pagination_can_reach_errors_beyond_latest_500_events(self):
  self.write([dict(event='api_error',call=i,cycle=1) for i in range(1005)]+[dict(event='fixture') for _ in range(600)])
  reader=ActivityReader();page=reader.page(self.path,failure='api_failures')
  self.assertEqual(page['events'][0]['call'],505)
  earlier=reader.page(self.path,page['before'],failure='api_failures')
  self.assertEqual(earlier['events'][0]['call'],5)
  oldest=reader.page(self.path,earlier['before'],failure='api_failures')
  self.assertEqual(len(oldest['events']),5);self.assertFalse(oldest['has_older'])
  self.assertEqual(oldest['failures']['counts']['api_failures'],1005)
 def test_incomplete_tail_is_not_counted_and_replacement_resets_cached_counts(self):
  self.write([dict(event='api_error',call=1)])
  reader=ActivityReader();reader.page(self.path)
  with self.path.open('a') as f:f.write('{"event":"api_error","call":2')
  self.assertEqual(reader.page(self.path)['failures']['counts']['api_failures'],1)
  with self.path.open('a') as f:f.write('}\n')
  self.assertEqual(reader.page(self.path)['failures']['counts']['api_failures'],2)
  self.write([dict(event='fixture')])
  self.assertEqual(reader.page(self.path)['failures']['counts']['api_failures'],0)
 def test_oversized_or_malformed_entries_do_not_claim_exact_zero(self):
  self.path.write_bytes(b'{"event":"huge","data":"'+b'x'*DETAIL_LIMIT+b'"}\ninvalid\n')
  summary=ActivityReader().page(self.path)['failures']
  self.assertFalse(summary['complete']);self.assertEqual(summary['unclassified_entries'],2)
 def test_assertion_only_rejection_and_incomplete_provider_response(self):
  tracker=FailureClassifier()
  for e in [dict(event='api_request',call=1),dict(event='proposal_rejected'),dict(event='api_request',call=2),dict(event='api_response',call=2,response=dict(status='incomplete'))]:tracker.observe(e)
  self.assertEqual(tracker.counts['rejected_responses'],1);self.assertEqual(tracker.counts['api_failures'],1)
 def test_incomplete_response_is_not_counted_again_as_protocol_rejection(self):
  t=FailureClassifier()
  t.observe(dict(event='api_response',cycle=1,call=1,response=dict(status='incomplete',output=[dict(type='custom_tool_call',call_id={})])))
  t.observe(dict(event='protocol_error',error='Incomplete response'))
  self.assertEqual(t.counts['api_failures'],1);self.assertEqual(t.counts['rejected_responses'],0)
 def test_cli_summary_and_filter_are_read_only_and_structured(self):
  self.write(fixture())
  with contextlib.redirect_stdout(io.StringIO()) as out:
   self.assertEqual(main(['summary','--home',str(self.home),'--json']),0)
  self.assertEqual(json.loads(out.getvalue())['failures']['counts']['command_failures'],1)
  with contextlib.redirect_stdout(io.StringIO()) as out:
   self.assertEqual(main(['events','--home',str(self.home),'--failure','api_failures','--json']),0)
  self.assertEqual(json.loads(out.getvalue())['event'],'api_error')
  with self.assertRaises(ValueError):ActivityReader().page(self.path,failure='invented')
