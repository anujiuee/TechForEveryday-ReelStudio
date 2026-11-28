"""Regression cases for observed production failures, without spending or uploads."""
import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
from store import Journal,atomic
from operations import Operations
from contracts import artifact,review
from workflow import readiness,require_acquisition
from context import build_context,stage_for
import test_controller as fixtures
from test_controller import Opener,Response
import controller

class HandoffTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name)/'project';self.p.mkdir();(self.p/'evidence').mkdir()
  self.s={'window':{'start':'2026-11-24T00:00:00Z','end':'2026-11-25T00:00:00Z'},'authors':{},'reviews':{},'tools':{}}
  self.j=Journal(Path(self.tmp.name)/'private');self.ops=Operations(self.p,self.j,Mock(),self.s,lambda:None)
 def reply(self,value):return {'kind':'model','finish_reason':'stop','content':json.dumps(value)}
 def test_acquisition_required_before_empty_discovery(self):
  with self.assertRaisesRegex(ValueError,'acquire actual sources'):require_acquisition(self.ops,'discovery.json')
  self.assertIn('source_scan',readiness(self.ops)['next_handoffs'][0])
 def test_real_scan_records_success_and_failure_without_fake_coverage(self):
  from discovery_tools import scan
  with patch('discovery_tools.SEEDS',[('models','https://one.example/feed'),('research','https://two.example/feed')]),patch('retrieval.fetch',side_effect=[b'<rss/>',OSError('failed')]):
   result=scan(self.ops)
  self.assertEqual(result['successful'],1);self.assertEqual(len(self.s['retrievals']),1)
  self.assertEqual(sum(r['kind']=='retrieval_failure' for r in self.j.all()),1)
 def test_duplicate_fetch_preserves_hashed_original(self):
  first=self.ops.store_source('https://one.example',b'original')
  second=self.ops.store_source('https://one.example',b'changed')
  self.assertEqual(first['receipt'],second['receipt']);self.assertEqual(self.ops.path(first['file']).read_bytes(),b'original')
 def test_missing_brief_duration_rejected(self):
  with self.assertRaises(ValueError):artifact(self.reply({'topic':'TEST','primary_url':'https://example.com','duration_reason':'TEST'}),'brief.json',self.ops)
 def test_false_discovery_schema_rejected(self):
  with self.assertRaises(ValueError):artifact(self.reply({'status':'shortfall','eligible_topics':[]}),'discovery.json',self.ops)
 def test_synthesis_receives_explicit_json_schema(self):
  prompt,_,_=build_context(self.ops,{'output':'discovery.json','task':'discovery'})
  self.assertIn('source_coverage',prompt);self.assertIn('output_contract',prompt);self.assertIn('qualified_shortfall_reason',prompt)
 def test_fake_timing_generation_rejected_before_model(self):
  with self.assertRaisesRegex(ValueError,'Measured captions'):self.ops.worker({'output':'src/timeline.json','task':'invent timing'})
  self.ops.client.request.assert_not_called()
 def test_pilot_render_does_not_overwrite_master(self):
  (self.p/'src').mkdir();(self.p/'src/index.tsx').write_text('// TEST');(self.p/'video_master.mp4').write_bytes(b'PRESERVE')
  def sandbox(args,timeout):Path(args[5]).write_bytes(b'FAKE_PILOT')
  with patch.object(self.ops,'sandbox',side_effect=sandbox):
   r=self.ops.dispatch({'action':'render','frames':'0-30'},None)
  self.assertTrue(r['output'].startswith('evidence/pilots/'));self.assertEqual((self.p/'video_master.mp4').read_bytes(),b'PRESERVE')
 def test_invented_retrieval_rejected(self):
  with self.assertRaises(ValueError):artifact(self.reply({'window':self.s['window'],'source_coverage':[{'retrieval_id':'FAKE'}],'candidates':[],'selected':{}}),'discovery.json',self.ops)
 def test_storyboard_must_preserve_exact_words(self):
  (self.p/'narration.txt').write_text('Exact canonical words.')
  with self.assertRaises(ValueError):artifact(self.reply({'scenes':[{'id':'s1','narration':'Different words.'}]}),'storyboard.json',self.ops)
 def test_invalid_tsx_rejected_without_execution(self):
  with self.assertRaisesRegex(ValueError,'TSX syntax invalid'):artifact({'content':'export const Test = () => <div>broken'},'src/Test.tsx',self.ops)
 def test_valid_tsx_parses_without_execution(self):
  text='throw new Error("MUST NOT EXECUTE"); export const Test = () => <div>Test</div>;'
  self.assertEqual(artifact({'content':text},'src/Test.tsx',self.ops),text)
 def test_valid_revise_is_accepted_as_evidence(self):
  self.assertEqual(review(self.reply({'verdict':'REVISE','required_repairs':['Change actual defect']}),'cover_review')['verdict'],'REVISE')
 def test_review_prose_rejected(self):
  with self.assertRaises(ValueError):review({'kind':'model','finish_reason':'stop','content':'Looks good'},'av_review')
 def test_redirect_to_private_address_is_blocked_before_second_request(self):
  import retrieval
  with patch('retrieval.socket.getaddrinfo',side_effect=[[(2,1,6,'',('8.8.8.8',443))],[(2,1,6,'',('127.0.0.1',443))]]),patch('retrieval.urllib.request.build_opener') as build:
   build.return_value.open.side_effect=retrieval.PublicRedirect('https://127.0.0.1/private')
   with self.assertRaisesRegex(ValueError,'Private source'):retrieval.fetch('https://example.com')
   self.assertEqual(build.return_value.open.call_count,1)
 def test_redirect_loops_are_bounded(self):
  import retrieval
  with self.assertRaisesRegex(ValueError,'redirect loop'):retrieval.fetch('https://example.com',_visited=('https://example.com',))
 def test_image_prompt_has_usable_prevoice_stage(self):self.assertEqual(stage_for('roughs/cover.prompt.txt'),'art_direction')
 def test_synthesis_context_with_many_sources_stays_bounded_and_honest(self):
  for i in range(16):self.ops.store_source('https://source'+str(i)+'.example',b'<html><script>irrelevant</script><p>Actual source</p></html>'+b' '*20000)
  prompt,hashes,receipt=build_context(self.ops,{'output':'discovery.json','task':'TEST'})
  self.assertLess(len(prompt),36000);self.assertEqual(len(hashes),16);self.assertNotIn('irrelevant',prompt)
 def test_many_feed_events_are_explicitly_excerpted(self):
  events=[{'url':'https://example.com/'+str(i),'timestamp':'2026-11-24T12:00:00Z','kind':'published_at'} for i in range(500)]
  r=self.ops.store_source('https://example.com/feed',b'raw')
  old=self.j.get(r['receipt']);old['events']=events;new=self.j.put(old);self.s['retrievals']=[new['id']]
  prompt,_,receipt=build_context(self.ops,{'output':'discovery.json','task':'TEST'})
  self.assertLess(len(prompt),36000);self.assertEqual(next(x['omitted_events'] for x in receipt['omitted'] if 'omitted_events' in x),492)

class FastFallbackTests(unittest.TestCase):
 setUp=fixtures.TransportTests.setUp
 client=fixtures.TransportTests.client
 def test_truncated_output_increases_budget_on_next_free_route(self):
  bad=json.loads(json.dumps(self.result));bad['choices'][0]['finish_reason']='length'
  class Sequence(Opener):
   def open(inner,request,timeout):
    inner.calls.append((request,timeout));return Response(json.dumps(bad if len(inner.calls)==1 else self.result).encode())
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'},{'platform':'kilo','model':'reflection/beam-free'}]})
  good=json.loads(json.dumps(self.result));good['_routed_via']={'platform':'kilo','model':'reflection/beam-free'}
  self.result=good
  op=Sequence();self.client(op).request('creator',[],family='writing',max_tokens=100)
  self.assertGreater(json.loads(op.calls[1][0].data)['max_tokens'],json.loads(op.calls[0][0].data)['max_tokens'])
 def test_timeout_advances_without_sleep_and_reports_activity(self):
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'},{'platform':'kilo','model':'reflection/beam-free'}]})
  op=Opener(error=TimeoutError());client=self.client(op);events=[];client.on_activity=events.append
  with patch('transport.time.sleep',side_effect=AssertionError('must not sleep')),self.assertRaises(RuntimeError):
   client.request('planner',[],family='planner',validate_response=controller.planner_reply)
  self.assertGreater(len(op.calls),1);self.assertTrue(all(timeout<=30 for _,timeout in op.calls));self.assertEqual(events[0]['type'],'model_attempt');self.assertEqual(events[1]['type'],'model_fallback')
 def test_revise_does_not_trigger_model_shopping(self):
  self.result['choices'][0]['message']['content']='{"verdict":"REVISE","required_repairs":["Actual defect"]}'
  op=Opener(self.result);r=self.client(op).request('cover_review',[],model='qwen3.8-27b',validate_response=lambda r:review(r,'cover_review'))
  self.assertEqual(len(op.calls),1);self.assertEqual(json.loads(r['content'])['verdict'],'REVISE')

if __name__=='__main__':unittest.main()
