"""Exact production failure regression: bad claimed approval must trigger free-route fallback."""
import copy,json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
import test_controller as fixtures
from store import atomic,digest
from production_policy import policy,policy_hash
from quality import ReviewProtocolError,script_review_evidence
from contracts import review
from operations import Operations

def approval(project):
 evidence={'file':'narration.txt','quote':(project/'narration.txt').read_text().strip(),'explanation':'Direct exact quotation from the supplied canonical input.'}
 reply={'script_sha256':digest(project/'narration.txt'),'voice_allowed':True,'material_repairs':[]}
 for section,names in [('factual_review',['f1','f2']),('retention_review',policy()['story']['retention_checks']),('packaging_review',['p1','p2'])]:reply[section]={'verdict':'PASS','checks':[{'check':name,'status':'PASS','evidence':copy.deepcopy(evidence)} for name in names]}
 return reply

class QuoteContractTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=Path(self.t.name);(self.p/'narration.txt').write_text('Exact canonical words in the actual script.')
 def test_production_failure_rejected_at_response_boundary(self):
  reply=approval(self.p);reply['factual_review']['checks'][0]['evidence']['quote']='A source detail that was never spoken or supplied here.'
  with self.assertRaisesRegex(ReviewProtocolError,'factual_review/f1 file=narration.txt'):review({'kind':'model','finish_reason':'stop','content':json.dumps(reply)},'script_review',self.p)
 def test_correct_quotes_are_accepted(self):self.assertTrue(script_review_evidence(approval(self.p),self.p))
 def test_valid_revise_is_not_discarded_for_another_grade(self):
  reply=approval(self.p);reply['retention_review']['verdict']='REVISE';reply['material_repairs']=['Opening promise is not resolved'];reply['retention_review']['checks'][0]['evidence']['quote']='An inexact quote does not turn a negative review into an approval.'
  self.assertFalse(script_review_evidence(reply,self.p));self.assertEqual(review({'kind':'model','finish_reason':'stop','content':json.dumps(reply)},'script_review',self.p)['retention_review']['verdict'],'REVISE')
 def test_json_evidence_matches_actual_string_value_not_escape_artifacts(self):
  atomic(self.p/'packaging.json',{'headline':'Exact visible\nheadline words'})
  reply=approval(self.p);e=reply['packaging_review']['checks'][0]['evidence'];e.update(file='packaging.json',quote='Exact visible\nheadline words')
  self.assertTrue(script_review_evidence(reply,self.p));e['quote']='Invented visible headline words'
  with self.assertRaises(ReviewProtocolError):script_review_evidence(reply,self.p)

class CacheRecoveryTests(unittest.TestCase):
 setUp=fixtures.GateTests.setUp
 add_review=fixtures.GateTests.add_review
 mutate_review=fixtures.GateTests.mutate_review
 def test_invalid_cached_approval_quarantined_and_replaced(self):
  original=self.j.get(self.s['reviews']['script_review']);good=json.loads(original['content'])
  bad_id=self.mutate_review('script_review',lambda r:r['factual_review']['checks'][0]['evidence'].update(quote='This quote was not in the actual input'))['id']
  bad_before=self.j.get(bad_id)['content'];client=Mock()
  def request(role,messages,hashes,**kwargs):
   self.assertIn(('google','gemini-3.5-flash-lite'),kwargs['defer_routes'])
   self.assertNotIn(('google','gemini-3.5-flash-lite'),kwargs['exclude_routes'])
   rec={'kind':'model','role':role,'finish_reason':'stop','content':json.dumps(good),'actual_route':{'platform':'nvidia','model':'TEST_ALTERNATIVE'},'artifact_hashes':hashes,'policy_sha256':policy_hash()}
   kwargs['validate_response'](rec);return self.j.put(rec)
  client.request.side_effect=request;ops=Operations(self.p,self.j,client,self.s,lambda:None);result=ops.review({'role':'script_review'})
  self.assertNotEqual(result['receipt'],bad_id);self.assertEqual(self.j.get(bad_id)['content'],bad_before);self.assertEqual(len(self.s['review_protocol_rejections']),1);self.assertTrue(script_review_evidence(result['review'],self.p));client.request.assert_called_once()
 def test_storyboard_drift_is_rejected_before_voice_credits(self):
  atomic(self.p/'storyboard.json',{'scenes':[{'id':'s1','narration':'Old different words.'}]})
  # Bind a fresh valid review to the actual changed input; the structural gate must still refuse.
  r=self.j.get(self.s['reviews']['script_review']);self.add_review('script_review',json.loads(r['content']),list(r['artifact_hashes']))
  with self.assertRaisesRegex(ValueError,'Storyboard narration differs'):self.g.pre_voice()
 def test_valid_cached_revise_does_not_call_another_model(self):
  old=self.mutate_review('script_review',lambda r:r['retention_review'].update(verdict='REVISE'))['id'];client=Mock();ops=Operations(self.p,self.j,client,self.s,lambda:None)
  result=ops.review({'role':'script_review'});self.assertTrue(result['cached']);self.assertEqual(result['receipt'],old);client.request.assert_not_called()

class EvidenceFallbackTests(unittest.TestCase):
 setUp=fixtures.TransportTests.setUp
 client=fixtures.TransportTests.client
 def test_bad_exact_quote_advances_to_another_actual_free_model(self):
  (self.p/'narration.txt').write_text('Exact canonical words in the actual script.');good=approval(self.p);bad=copy.deepcopy(good);bad['factual_review']['checks'][0]['evidence']['quote']='Never present in the actual narration file.'
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'},{'platform':'kilo','model':'reflection/beam-free'}]})
  outputs=[]
  for route,reply in [({'platform':'groq','model':'qwen/qwen3.8-27b'},bad),({'platform':'kilo','model':'reflection/beam-free'},good)]:outputs.append({'_routed_via':route,'choices':[{'finish_reason':'stop','message':{'content':json.dumps(reply)}}],'usage':{'total_tokens':100}})
  class Sequence(fixtures.Opener):
   def open(inner,request,timeout):inner.calls.append((request,timeout));return fixtures.Response(json.dumps(outputs[len(inner.calls)-1]).encode())
  op=Sequence();client=self.client(op);r=client.request('script_review',[],family='review',validate_response=lambda r:review(r,'script_review',self.p))
  self.assertEqual(len(op.calls),2);self.assertEqual(r['actual_route']['platform'],'kilo');self.assertEqual([x['reason'] for x in client.journal.all() if x['kind']=='model_failure'],['invalid_review_evidence'])


class DeadlineAndSupervisorTests(unittest.TestCase):
 def test_hard_deadline_cancels_a_child_that_keeps_emitting_keepalive_bytes(self):
  import time
  from hard_http import request
  with tempfile.TemporaryDirectory() as t:
   worker=Path(t)/'keepalive.py';worker.write_text("import sys,time\nsys.stdin.buffer.read()\nwhile True:\n sys.stdout.write(' ');sys.stdout.flush();time.sleep(.02)\n")
   start=time.monotonic()
   with self.assertRaises(TimeoutError):request({},Path(t)/'unused.json',.2,worker=worker)
   self.assertLess(time.monotonic()-start,1.5)
 def test_waiting_worker_retries_same_job_and_completes(self):
  import controller,time
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t,patch.object(controller,'STATE_ROOT',Path(t)/'state'):
   s={'id':'a'*32,'project':t,'step':10,'status':'blocked','preview':True};controller.save(s);calls=[]
   def run(job,max_steps,max_seconds,supervised):
    calls.append(job)
    result={**s,'status':'waiting_for_models' if len(calls)==1 else 'complete','next_retry_at':time.time()-.01,'step':10 if len(calls)==1 else 11}
    controller.save(result);return result
   with patch.object(controller,'run',side_effect=run):result=controller.work(s['id'],max_steps=5,max_seconds=2)
   self.assertEqual(result['status'],'complete');self.assertEqual(calls,[s['id'],s['id']])
 def test_supervisor_does_not_retry_a_terminal_attention_result(self):
  import controller
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t,patch.object(controller,'STATE_ROOT',Path(t)/'state'):
   s={'id':'b'*32,'project':t,'step':1,'status':'new','preview':True};controller.save(s)
   with patch.object(controller,'run',return_value={**s,'status':'needs_attention'}) as run:result=controller.work(s['id'],max_seconds=2)
   self.assertEqual(result['status'],'needs_attention');run.assert_called_once()
 def test_low_level_run_cannot_start_while_supervisor_owns_job(self):
  import controller,fcntl
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as t,patch.object(controller,'STATE_ROOT',Path(t)/'state'):
   s={'id':'c'*32,'project':t,'step':1,'status':'waiting_for_models','preview':True};controller.save(s)
   with (controller.state_path(s['id']).parent/'supervisor.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    self.assertEqual(controller.run(s['id'])['status'],'already_running')

if __name__=='__main__':unittest.main()
