"""Synthetic fixtures are never release evidence or live platform tests."""
import base64,copy,hashlib,io,json,tempfile,time,unittest,urllib.error
from pathlib import Path
from unittest.mock import patch
from store import Journal,atomic,digest
from transport import FreeRouterClient,BASE_URL,media_digests
from quality import Gates,WEIGHTS,assert_pass
from operations import Operations,REVIEW_FILES
from production_policy import policy,policy_hash,validate_duration,validate_delivery,required_delivery_files
import controller

class Response(io.BytesIO):
 def __enter__(self):return self
 def __exit__(self,*args):self.close()
class Opener:
 def __init__(self,result=None,error=None):self.result=result;self.error=error;self.calls=[]
 def open(self,request,timeout):
  self.calls.append((request,timeout))
  if self.error:raise self.error
  return Response(json.dumps(self.result).encode())

class TransportTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name);self.addCleanup(self.temp.cleanup)
  atomic(self.p/'client.json',{'baseURL':BASE_URL,'model':'auto:reelstudio','apiKey':'FAKE_TEST_SECRET'})
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'}]})
  self.result={'_routed_via':{'platform':'groq','model':'qwen/qwen3.8-27b'},'choices':[{'finish_reason':'stop','message':{'content':'{"ok":true}'}}],'usage':{'total_tokens':12}}
 def client(self,opener):return FreeRouterClient(self.p/'private',config_path=self.p/'client.json',inventory_path=self.p/'inventory.json',opener=opener)
 def test_auth_actual_reply_and_private_signature(self):
  op=Opener(self.result);c=self.client(op);r=c.request('test',[{'role':'user','content':'hi'}],model='qwen3.8-27b',max_tokens=100)
  self.assertEqual(op.calls[0][0].get_header('Authorization'),'Bearer FAKE_TEST_SECRET');self.assertEqual(c.journal.get(r['id'])['content'],'{"ok":true}')
  self.assertFalse(any('FAKE_TEST_SECRET' in f.read_text() for f in (self.p/'private/receipts').glob('*.json')))
 def test_endpoint_guard(self):
  atomic(self.p/'client.json',{'baseURL':'https://api.openai.com/v1','model':'auto:reelstudio','apiKey':'FAKE_TEST_SECRET'});op=Opener(self.result)
  with self.assertRaises(ValueError):self.client(op).request('test',[],model='qwen3.8-27b')
  self.assertEqual(op.calls,[])
 def test_unapproved_model(self):
  with self.assertRaises(ValueError):self.client(Opener(self.result)).request('test',[],model='paid-model')
 def test_wrong_task_profile_rejected_before_request(self):
  op=Opener(self.result)
  with self.assertRaises(ValueError):self.client(op).request('test',[],family='review',model='auto:reelstudio-code')
  self.assertEqual(op.calls,[])
 def test_truncation_not_accepted(self):
  self.result['choices'][0]['finish_reason']='length'
  with self.assertRaises(RuntimeError):self.client(Opener(self.result)).request('test',[],model='qwen3.8-27b')
 def test_unknown_actual_provider_rejected(self):
  self.result['_routed_via']={'platform':'openai','model':'gpt-6'}
  with self.assertRaises(RuntimeError):self.client(Opener(self.result)).request('test',[],model='qwen3.8-27b')
 def test_error_body_and_keys_never_logged(self):
  err=urllib.error.HTTPError(BASE_URL,429,'error',{'Retry-After':'3600'},io.BytesIO(b'Bearer FAKE_TEST_SECRET'))
  c=self.client(Opener(error=err))
  with self.assertRaises(RuntimeError) as ctx:c.request('test',[],model='qwen3.8-27b')
  self.assertNotIn('FAKE_TEST_SECRET',str(ctx.exception));self.assertFalse(any('FAKE_TEST_SECRET' in p.read_text() for p in (self.p/'private/receipts').glob('*.json')))
  with self.assertRaises(RuntimeError):c.request('test',[],model='qwen3.8-27b')
  self.assertEqual(len(c.opener.calls),1)
 def test_planner_prose_falls_back_with_receipts_and_usage(self):
  from usage import summarize
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'},{'platform':'kilo','model':'reflection/beam-free'}]})
  bad=copy.deepcopy(self.result);bad['choices'][0]['message']['content']='Need to create brief.json first.'
  good=copy.deepcopy(self.result);good['_routed_via']={'platform':'kilo','model':'reflection/beam-free'};good['choices'][0]['message']['content']='{"action":"files"}'
  class Sequence(Opener):
   def open(inner,request,timeout):
    inner.calls.append((request,timeout));return Response(json.dumps(bad if len(inner.calls)==1 else good).encode())
  op=Sequence();client=self.client(op)
  r=client.request('planner',[{'role':'user','content':'continue'}],family='planner',validate_response=controller.planner_reply)
  self.assertEqual(controller.planner_reply(r),{'action':'files'})
  records=client.journal.all();failed=[r for r in records if r['kind']=='model_failure']
  self.assertEqual(len(failed),1);self.assertEqual(failed[0]['reason'],'invalid_planner_protocol')
  self.assertEqual(failed[0]['content'],'Need to create brief.json first.')
  self.assertEqual(summarize(records)['known_total_tokens'],24)
  self.assertIn('Return ONLY one JSON object',json.loads(op.calls[1][0].data)['messages'][-1]['content'])
 def test_all_planner_routes_invalid_block_without_action(self):
  self.result['choices'][0]['message']['content']='Let me create brief.json.'
  op=Opener(self.result);client=self.client(op)
  with self.assertRaisesRegex(RuntimeError,'MODEL_BLOCKED'):
   client.request('planner',[],family='planner',validate_response=controller.planner_reply)
  self.assertLessEqual(len(op.calls),5)
  self.assertFalse(any(r['kind']=='model' for r in client.journal.all()))
 def test_other_tasks_do_not_receive_planner_validation(self):
  self.result['choices'][0]['message']['content']='Ordinary requested file text.'
  r=self.client(Opener(self.result)).request('creator',[],model='qwen3.8-27b')
  self.assertEqual(r['content'],'Ordinary requested file text.')
 def test_actual_embedded_media_digest(self):
  data=b'EXPLICIT_FAKE_MEDIA_FIXTURE';url='data:video/mp4;base64,'+base64.b64encode(data).decode()
  self.assertEqual(media_digests([{'content':[{'type':'image_url','image_url':{'url':url}}]}])[0]['sha256'],hashlib.sha256(data).hexdigest())

class GateTests(unittest.TestCase):
 def setUp(self):
  self.discovery=patch('discovery.validate',return_value={'verdict':'PASS'});self.discovery.start();self.addCleanup(self.discovery.stop)
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);base=Path(self.temp.name);self.p=base/'project';self.p.mkdir();self.j=Journal(base/'PRIVATE')
  files={'narration.txt':'Known canonical words.\n','narration.mp3':'SYNTHETIC_TEST_AUDIO','video_master.mp4':'SYNTHETIC_TEST_VIDEO','thumbnail.jpg':'SYNTHETIC_TEST_IMAGE','subtitles.srt':'SYNTHETIC_TEST_SRT','sources.md':'SIMULATED_TEST_SOURCE','brief.json':json.dumps({'target_duration_seconds':41,'duration_reason':'TEST'}),'packaging.json':'{}','project.json':'{}','src/index.tsx':'// TEST','src/captions.json':'[]','instagram_caption.txt':'TEST','youtube_title_description.txt':'TEST','publish-request.json':json.dumps({'publish':True,'preview':False})}
  files.update({'script.md':'Known canonical words.','visual_direction.md':'SIMULATED art direction','storyboard.json':json.dumps({'scenes':[{'id':'s1','narration':'Known canonical words.'}]}),'on_screen_text.json':json.dumps({'scenes':[{'id':'s1','texts':['TEST LABEL']}]}),'evidence/detected_on_screen_text.json':'{}'})
  for n,t in files.items():f=self.p/n;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(t)
  atomic(self.p/'evidence/text-integrity.json',{'status':'PASS','canonical_sha256':digest(self.p/'on_screen_text.json')})
  author=self.j.put({'kind':'artifact_author','actual_route':{'platform':'kilo','model':'reflection/beam-free'},'artifact_hashes':{'narration.txt':digest(self.p/'narration.txt')}})
  rights=self.j.put({'kind':'operator_rights','plan':'Creator','evidence_sha256':'SIMULATED_NOT_A_LICENSE','expires_at':time.time()+1000})
  self.s={'preview':False,'authors':{'narration.txt':author['id']},'rights_receipt':rights['id'],'reviews':{},'tools':{}}
  self.g=Gates(self.p,self.j,self.s)
  pre={'script_sha256':digest(self.p/'narration.txt'),'voice_allowed':True,'material_repairs':[]}
  evidence={'file':'narration.txt','quote':'Known canonical words.','explanation':'Synthetic fixture checks the exact canonical sentence.'}
  for key,ids in [('factual_review',['facts1','facts2']),('retention_review',policy()['story']['retention_checks']),('packaging_review',['packaging1','packaging2'])]:pre[key]={'verdict':'PASS','checks':[{'status':'PASS','check':name,'evidence':evidence} for name in ids]}
  self.add_review('script_review',pre,REVIEW_FILES['script_review'])
  self.hard={'a':'PASS','b':'PASS','c':'PASS'}
  for op,names in [('voice',['narration.txt','narration.mp3']),('captions',['narration.txt','narration.mp3','subtitles.srt','src/captions.json']),('inspect',['video_master.mp4','narration.txt','subtitles.srt']),('bounds',['video_master.mp4','src/index.tsx','project.json','on_screen_text.json','evidence/text-integrity.json','evidence/detected_on_screen_text.json']),('proofs',['video_master.mp4']),('cover_crops',['thumbnail.jpg'])]:
   rec=self.j.put({'kind':'tool','operation':op,'success':True,'artifact_hashes':self.g.hashes(names),'voice_id':'YOUR_ELEVENLABS_VOICE_ID','pre_voice_receipt':self.s['reviews']['script_review']});self.s['tools'][op]=rec['id']
  media=[{'mime':'video/mp4','sha256':digest(self.p/'video_master.mp4')}]
  self.add_review('av_review',{'verdict':'PASS','hard_checks':self.hard,'received_modalities':['video','audio'],'complete_audio_transcript':'Known canonical words.'},['video_master.mp4','narration.txt'],media)
  self.add_review('visual_review',{'verdict':'PASS','hard_checks':self.hard,'category_scores':{'visual':9.3},'overall_score':9.3},['video_master.mp4'],[{'mime':'image/jpeg','sha256':'SIMULATED_PROOF'}])
  imgs=[{'mime':'image/jpeg','sha256':digest(self.p/'thumbnail.jpg')}]+[{'mime':'image/jpeg','sha256':'SIMULATED_CROP_'+str(i)} for i in range(3)]
  self.add_review('cover_review',{'verdict':'PASS','hard_checks':self.hard,'category_scores':{'cover':9.3},'overall_score':9.3},['thumbnail.jpg'],imgs)
  self.add_review('copy_review',{'verdict':'PASS','hard_checks':self.hard},['instagram_caption.txt','youtube_title_description.txt','narration.txt','sources.md'])
  self.add_review('rubric_review',{'verdict':'PASS','hard_checks':self.hard,'category_scores':{k:9.4 for k in WEIGHTS},'weights_percent':WEIGHTS},['video_master.mp4','thumbnail.jpg','narration.txt'],media)
 def add_review(self,role,reply,names,media=None,route=None):
  rec=self.j.put({'kind':'model','role':role,'policy_sha256':policy_hash(),'finish_reason':'stop','actual_route':route or {'platform':'google','model':'gemini-3.5-flash-lite'},'artifact_hashes':self.g.hashes(names),'content':json.dumps(reply),'media':media or []});self.s['reviews'][role]=rec['id'];return rec
 def mutate_review(self,role,mutator):
  rec=self.j.get(self.s['reviews'][role]);reply=json.loads(rec['content']);mutator(reply);return self.add_review(role,reply,list(rec['artifact_hashes']),rec.get('media'),rec['actual_route'])
 def test_positive_simulated_gate(self):self.assertEqual(round(self.g.local_release()[1],1),9.4)
 def test_stale_script(self):
  (self.p/'narration.txt').write_text('changed')
  with self.assertRaises(ValueError):self.g.local_release()
 def test_revise_cannot_be_overridden_by_public_true(self):
  self.mutate_review('script_review',lambda r:r['retention_review'].update(verdict='REVISE'));self.s['factual_pass']=True
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_missing_prevoice_checklist(self):
  self.mutate_review('script_review',lambda r:r['retention_review'].update(checks=[]))
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_same_actual_model(self):
  rec=self.j.get(self.s['reviews']['script_review']);self.add_review('script_review',json.loads(rec['content']),list(rec['artifact_hashes']),route={'platform':'kilo','model':'reflection/beam-free'})
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_tampered_private_receipt(self):
  identifier=self.s['reviews']['av_review'];path=self.j.path/'receipts'/(identifier+'.json');obj=json.loads(path.read_text());obj['record']['content']='{"verdict":"PASS"}';atomic(path,obj)
  with self.assertRaises(ValueError):self.g.local_release()
 def test_public_approval_is_not_authority(self):
  atomic(self.p/'release-qa.json',{'approved':True,'score':10});self.s['reviews'].pop('av_review')
  with self.assertRaises((ValueError,FileNotFoundError)):self.g.local_release()
 def test_missing_actual_video_payload(self):
  r=self.j.get(self.s['reviews']['av_review']);self.add_review('av_review',json.loads(r['content']),list(r['artifact_hashes']),[])
  with self.assertRaises(ValueError):self.g.local_release()
 def test_audio_only_is_not_full_av(self):
  self.mutate_review('av_review',lambda r:r.update(received_modalities=['audio']))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_full_transcript_mismatch(self):
  self.mutate_review('av_review',lambda r:r.update(complete_audio_transcript='Wrong words'))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_changed_master_invalidates_tool_and_reviews(self):
  (self.p/'video_master.mp4').write_text('changed')
  with self.assertRaises(ValueError):self.g.local_release()
 def test_empty_categories_rejected(self):
  self.mutate_review('rubric_review',lambda r:r.update(category_scores={},overall_score=10))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_weights_cannot_be_replaced(self):
  self.mutate_review('rubric_review',lambda r:r.update(weights_percent={k:1 for k in WEIGHTS}))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_missing_weights_rejected(self):
  self.mutate_review('rubric_review',lambda r:r.pop('weights_percent'))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_empty_required_repairs_cannot_hide_material_repairs(self):
  with self.assertRaises(ValueError):assert_pass({'verdict':'PASS','required_repairs':[],'material_repairs':['Fix actual defect']})
 def test_low_category_not_averaged_away(self):
  self.mutate_review('rubric_review',lambda r:r['category_scores'].update(voice_and_audio=8.4))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_nine_is_not_above_nine(self):
  self.mutate_review('rubric_review',lambda r:r.update(category_scores={k:9.0 for k in WEIGHTS}))
  with self.assertRaises(ValueError):self.g.local_release()
 def test_preview_never_authorizes_release(self):
  self.s['preview']=True
  with self.assertRaises(ValueError):self.g.local_release()
 def test_expired_rights(self):
  r=self.j.put({'kind':'operator_rights','plan':'Creator','evidence_sha256':'TEST','expires_at':0});self.s['rights_receipt']=r['id']
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_reserved_and_traversal_writes(self):
  ops=Operations(self.p,self.j,None,self.s,lambda:None)
  for n in ['release-qa.json','src/../release-qa.json','../escape.txt','evidence/controller-tools/fake.json']:
   with self.assertRaises(ValueError):ops.path(n,True)
 def test_guide_traversal_never_reads_outside_allowed_guides(self):
  ops=Operations(self.p,self.j,None,self.s,lambda:None)
  for name in ['@guide/agent-prompts/../../../../.config/private.txt','@guide/agent-prompts/../reel-tools/elevenlabs.py','@guide//etc/passwd']:
   with self.assertRaises(ValueError):ops.dispatch({'action':'read','path':name},None)
 def test_preview_voice_and_publish_have_no_side_effect(self):
  self.s['preview']=True;ops=Operations(self.p,self.j,None,self.s,lambda:None)
  with patch('operations.subprocess.run') as call:
   with self.assertRaises(ValueError):ops.voice()
   with self.assertRaises(ValueError):ops.publish()
   call.assert_not_called()
 def test_final_publisher_validator_is_called(self):
  import sys
  sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'publishing'))
  with patch('common.validate_release',return_value=({},'TEST')) as validate:
   receipt=self.g.approve(probe=False);self.assertTrue(receipt['approved']);validate.assert_called_once();self.assertEqual(receipt['evidence']['rights_review'],'evidence/controller/voice_rights.json')
  original=(self.p/'release-qa.json').read_bytes()
  with patch('common.validate_release',side_effect=ValueError('DECODE_FAIL')):
   with self.assertRaises(ValueError):self.g.approve()
  self.assertEqual((self.p/'release-qa.json').read_bytes(),original)

class PolicyEnforcementTests(unittest.TestCase):
 setUp=GateTests.setUp
 add_review=GateTests.add_review
 mutate_review=GateTests.mutate_review
 # New checks exercise gaps independently of the original gate regression suite.
 def test_each_named_retention_check_required(self):
  original=self.j.get(self.s['reviews']['script_review']);reply=json.loads(original['content'])
  for name in policy()['story']['retention_checks']:
   with self.subTest(check=name):
    candidate=copy.deepcopy(reply);candidate['retention_review']['checks']=[x for x in candidate['retention_review']['checks'] if x['check']!=name]
    self.add_review('script_review',candidate,list(original['artifact_hashes']))
    with self.assertRaises(ValueError):self.g.pre_voice()
 def test_eight_duplicate_retention_names_rejected(self):
  self.mutate_review('script_review',lambda r:r['retention_review'].update(checks=[r['retention_review']['checks'][0]]*8))
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_invented_quote_rejected(self):
  self.mutate_review('script_review',lambda r:r['retention_review']['checks'][0]['evidence'].update(quote='This phrase does not exist in the source'))
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_generic_unquoted_check_rejected(self):
  self.mutate_review('script_review',lambda r:r['retention_review']['checks'][0].update(evidence='Looks good'))
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_changed_policy_invalidates_prevoice_approval(self):
  r=self.j.get(self.s['reviews']['script_review']);r['policy_sha256']='OLD';self.s['reviews']['script_review']=self.j.put(r)['id']
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_text_plan_revision_invalidates_script_review(self):
  atomic(self.p/'on_screen_text.json',{'scenes':[{'id':'s1','texts':['A DIFFERENT PROMISE']} ]})
  with self.assertRaises(ValueError):self.g.pre_voice()
 def test_failed_text_comparison_blocks_release(self):
  atomic(self.p/'evidence/text-integrity.json',{'status':'REVISE','missing':['real wording']})
  with self.assertRaises(ValueError):self.g.local_release()

class ContextAndDeliveryTests(unittest.TestCase):
 setUp=GateTests.setUp
 add_review=GateTests.add_review
 def test_missing_critical_context_blocks_before_api(self):
  from unittest.mock import Mock
  (self.p/'visual_direction.md').unlink();client=Mock();ops=Operations(self.p,self.j,client,self.s,lambda:None)
  with self.assertRaisesRegex(ValueError,'TASK_CONTEXT_BLOCKED'):ops.worker({'output':'narration.txt','task':'Write script'})
  client.request.assert_not_called()
 def test_stage_context_automatic_and_omissions_explicit(self):
  from context import build_context
  (self.p/'optional.md').write_text('Z'*7000);ops=Operations(self.p,self.j,None,self.s,lambda:None)
  prompt,hashes,receipt=build_context(ops,{'output':'narration.txt','task':'Bounded task','context_files':['optional.md']})
  self.assertIn('visual_direction.md',hashes);self.assertIn('sources.md',hashes);self.assertIn('general_viewer_relevance',prompt)
  self.assertEqual(receipt['omitted'][0]['omitted_characters'],3000);self.assertIn('OMITTED CONTEXT',prompt)
 def test_required_context_never_truncated(self):
  from context import build_context
  (self.p/'sources.md').write_text('X'*(policy()['worker_context']['maximum_characters']+1000));ops=Operations(self.p,self.j,None,self.s,lambda:None)
  with self.assertRaisesRegex(ValueError,'critical context exceeds'):build_context(ops,{'output':'narration.txt','task':'Bounded task'})
 def test_direct_production_write_cannot_bypass_context(self):
  ops=Operations(self.p,self.j,None,self.s,lambda:None)
  with self.assertRaisesRegex(ValueError,'Use generate'):ops.dispatch({'action':'write','path':'narration.txt','text':'Changed'},None)
 def test_delivery_builder_exports_bound_receipts_and_full_manifest(self):
  from delivery import prepare
  for name in required_delivery_files(False):
   f=self.p/name;f.parent.mkdir(parents=True,exist_ok=True)
   if not f.exists():f.write_text('{}' if f.suffix=='.json' else 'SYNTHETIC DELIVERY FIXTURE')
  self.s.update(preview=True,created_at=time.time());ops=Operations(self.p,self.j,None,self.s,lambda:None)
  prepare(ops)
  self.assertIn(self.s['reviews']['script_review'],(self.p/'retention_review.md').read_text())
  manifest=json.loads((self.p/'production_manifest.json').read_text());self.assertEqual(manifest['assets']['visual_direction.md'],digest(self.p/'visual_direction.md'))
  self.assertIn('src/index.tsx',json.loads((self.p/'editable-project.json').read_text())['source_hashes'])
  (self.p/'visual_direction.md').unlink()
  with self.assertRaises(ValueError):prepare(ops)
 def test_delivery_requires_editable_art_direction_reviews_timings(self):
  for name in required_delivery_files(False):
   f=self.p/name;f.parent.mkdir(parents=True,exist_ok=True)
   if not f.exists():f.write_text('SYNTHETIC DELIVERY FIXTURE')
  validate_delivery(self.p,False)
  for name in ['visual_direction.md','src/index.tsx','timings.json','retention_review.md']:
   original=(self.p/name).read_bytes();(self.p/name).unlink()
   with self.subTest(name=name),self.assertRaises(ValueError):validate_delivery(self.p,False)
   (self.p/name).write_bytes(original)

class DurationPolicyTests(unittest.TestCase):
 def test_gap_boundaries_accepted_without_padding(self):
  for seconds in [30,44.999,45,45.5,49.999,50,60,89.999]:
   with self.subTest(seconds=seconds):validate_duration(seconds)
 def test_outer_bounds_and_nonfinite_rejected(self):
  for seconds in [29.999,90,float('nan'),float('inf'),True]:
   with self.subTest(seconds=seconds),self.assertRaises(ValueError):validate_duration(seconds)
 def test_explicit_cap_and_existing_short_request_still_control(self):
  validate_duration(45,{'max_duration_seconds':45})
  with self.assertRaises(ValueError):validate_duration(45.01,{'max_duration_seconds':45})
  with self.assertRaises(ValueError):validate_duration(45,request={'duration_policy':'explicit_user_short_under_45'})

class PublisherPolicyIntegrationTests(unittest.TestCase):
 def setUp(self):
  import sys
  sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'publishing'))
  import common
  self.common=common;self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=self.root/'reels/fixture';self.p.mkdir(parents=True)
  self.scope=patch.object(common,'ROOT',self.root);self.scope.start();self.addCleanup(self.scope.stop)
  for name in common.REQUIRED:(self.p/name).write_text('SYNTHETIC FILE')
  (self.p/'youtube_title_description.txt').write_text('Synthetic title')
  (self.p/'evidence').mkdir();(self.p/'evidence/actual-check.json').write_text('{}')
  atomic(self.p/'publish-request.json',{'publish':True,'preview':False,'created_at':time.time(),'content_type':'ai_update','made_for_kids':False,'contains_synthetic_media':True})
  atomic(self.p/'release-qa.json',{'approved':True,'score':9.4,'category_scores':{k:9.4 for k in WEIGHTS},'checks':{k:True for k in common.GATES},'evidence':{k:'evidence/actual-check.json' for k in common.GATES},'sha256':{n:digest(self.p/n) for n in common.REQUIRED+['publish-request.json']}})
  self.cfg={'authorized_from':0,'youtube':{'playlists':{'ai_update':'TEST'}}}
 def test_actual_evidence_files_and_gap_durations_are_accepted(self):
  for seconds in [45,45.5,48,49.999]:
   probe={'format':{'duration':str(seconds)},'streams':[{'codec_type':'video','width':1080,'height':1920,'r_frame_rate':'30/1'},{'codec_type':'audio'}]}
   with self.subTest(seconds=seconds),patch.object(self.common.subprocess,'check_output',return_value=json.dumps(probe).encode()),patch.object(self.common.subprocess,'run'):
    self.common.validate_release(self.p,self.cfg)
 def test_directory_is_not_an_evidence_file(self):
  receipt=json.loads((self.p/'release-qa.json').read_text());receipt['evidence'][self.common.GATES[0]]='evidence';atomic(self.p/'release-qa.json',receipt)
  with self.assertRaises(ValueError):self.common.validate_release(self.p,self.cfg,probe=False)
 def test_external_evidence_cannot_pass(self):
  outside=self.root/'outside.json';outside.write_text('{}');receipt=json.loads((self.p/'release-qa.json').read_text());receipt['evidence'][self.common.GATES[0]]=str(outside);atomic(self.p/'release-qa.json',receipt)
  with self.assertRaises(ValueError):self.common.validate_release(self.p,self.cfg,probe=False)

class RuntimeTests(unittest.TestCase):
 def test_latest_production_status_resolves_without_selecting_preview(self):
  from contextlib import redirect_stdout
  with tempfile.TemporaryDirectory() as tmp,patch('controller.STATE_ROOT',Path(tmp)):
   job='c'*32;atomic(Path(tmp)/'latest-production.json',{'id':job});atomic(controller.state_path(job),{'id':job,'status':'blocked','preview':False})
   output=io.StringIO()
   with patch('sys.argv',['controller.py','status','latest-production']),redirect_stdout(output):controller.main()
   self.assertEqual(json.loads(output.getvalue())['id'],job)
 def test_latest_production_pointer_rejects_preview(self):
  with tempfile.TemporaryDirectory() as tmp,patch('controller.STATE_ROOT',Path(tmp)):
   job='d'*32;atomic(Path(tmp)/'latest-production.json',{'id':job});atomic(controller.state_path(job),{'id':job,'status':'new','preview':True})
   with patch('sys.argv',['controller.py','status','latest-production']),self.assertRaisesRegex(ValueError,'never select a preview'):controller.main()

 def test_completed_job_resume_does_not_call_model(self):
  with tempfile.TemporaryDirectory() as tmp:
   s={'id':'a'*32,'project':tmp,'status':'preview_complete'}
   with patch('controller.STATE_ROOT',Path(tmp)/'private'):
    atomic(controller.state_path(s['id']),s)
    with patch('controller.FreeRouterClient') as call:self.assertEqual(controller.run(s['id']),s);call.assert_not_called()
 def test_second_owner_does_not_execute(self):
  import fcntl
  with tempfile.TemporaryDirectory() as tmp:
   s={'id':'b'*32,'project':tmp,'status':'new'}
   with patch('controller.STATE_ROOT',Path(tmp)/'private'):
    atomic(controller.state_path(s['id']),s);path=controller.state_path(s['id']).parent/'worker.lock'
    with path.open('a') as f:
     fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
     self.assertEqual(controller.run(s['id'])['status'],'already_running')

class RetrievalTests(unittest.TestCase):
 def test_pinned_public_connection_rejects_private_peer(self):
  import retrieval
  from unittest.mock import Mock
  raw=Mock();raw.getpeername.return_value=('127.0.0.1',443)
  with patch('retrieval.socket.getaddrinfo',return_value=[(2,1,6,'',('8.8.8.8',443))]),patch('retrieval.socket.create_connection',return_value=raw) as connect:
   with self.assertRaises(ValueError):retrieval.fetch('https://example.com/news')
   self.assertEqual(connect.call_args.args[0],('8.8.8.8',443));raw.close.assert_called_once()
 def test_private_dns_answer_never_connects(self):
  import retrieval
  with patch('retrieval.socket.getaddrinfo',return_value=[(2,1,6,'',('192.168.1.1',443))]),patch('retrieval.socket.create_connection') as connect:
   with self.assertRaises(ValueError):retrieval.fetch('https://example.com/news')
   connect.assert_not_called()

class DiscoveryTests(unittest.TestCase):
 def test_modified_date_is_not_publication(self):
  from discovery import events
  data=b'<script type="application/ld+json">{"dateModified":"2026-11-24T00:00:00Z"}</script>'
  self.assertEqual(events(data,'https://example.com/article'),[])
 def test_original_rss_timezone(self):
  from discovery import events
  data=b'<rss><channel><item><link>https://example.com/original</link><pubDate>Mon, 23 Nov 2026 17:00:00 GMT</pubDate></item></channel></rss>'
  self.assertEqual(events(data,'https://example.com/feed')[0]['timestamp'],'2026-11-23T17:00:00+00:00')
 def test_date_only_rejected(self):
  from discovery import timestamp
  with self.assertRaises(ValueError):timestamp('2026-11-24')
 def test_modified_atom_entry_not_fresh(self):
  from discovery import events
  data=b'<feed><entry><link href="https://example.com/original"/><updated>2026-11-24T00:00:00Z</updated></entry></feed>'
  self.assertEqual(events(data,'https://example.com/feed'),[])
 def test_original_jsonld_date(self):
  from discovery import events
  data=b'<script type="application/ld+json">{"@type":"NewsArticle","url":"https://example.com/article","datePublished":"2026-11-23T17:00:00Z"}</script>'
  self.assertEqual(events(data,'https://example.com/article')[0]['kind'],'datePublished')
 def test_related_article_without_url_cannot_date_parent(self):
  from discovery import events
  data=b'<script type="application/ld+json">{"@type":"WebPage","related":{"datePublished":"2026-11-24T00:00:00Z"}}</script>'
  self.assertEqual(events(data,'https://example.com/old'),[])

class DiscoveryGateTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=Path(self.t.name)/'p';self.p.mkdir();self.j=Journal(Path(self.t.name)/'private')
  self.s={'window':{'start':'2026-11-23T00:00:00Z','end':'2026-11-24T00:00:00Z'},'authors':{},'reviews':{}}
  coverage=[]
  for n in range(12):
   url=f'https://source{n%6}.example/feed{n}';file=f'source{n}.txt';(self.p/file).write_text('SYNTHETIC SOURCE')
   rec=self.j.put({'kind':'retrieval','url':url,'file':file,'sha256':digest(self.p/file),'events':[{'url':f'https://source{n%6}.example/event{n}','timestamp':'2026-11-23T12:00:00Z'}]})
   coverage.append({'url':url,'retrieval_id':rec['id'],'category':['models','apps','open_source','research'][n%4]})
  self.d={'window':self.s['window'],'source_coverage':coverage,'candidates':[{'primary_url':f'https://source{n}.example/event{n}','announced_at':'2026-11-23T12:00:00Z','eligible':True} for n in range(3)],'selected':{'primary_url':'https://source0.example/event0'}}
  (self.p/'sources.md').write_text('SIMULATED');atomic(self.p/'brief.json',{'primary_url':'https://source0.example/event0'})
  self.seal()
 def seal(self,decision='PROCEED'):
  atomic(self.p/'discovery.json',self.d);names=['discovery.json','sources.md','brief.json'];hashes={n:digest(self.p/n) for n in names}
  author=self.j.put({'kind':'artifact_author','actual_route':{'platform':'groq','model':'qwen'},'artifact_hashes':{'discovery.json':hashes['discovery.json']}});self.s['authors']['discovery.json']=author['id']
  rec=self.j.put({'kind':'model','role':'discovery_review','finish_reason':'stop','actual_route':{'platform':'google','model':'gemini'},'artifact_hashes':hashes,'content':json.dumps({'verdict':'PASS','decision':decision,'required_repairs':[],'source_categories':{x['retrieval_id']:x['category'] for x in self.d['source_coverage']}})});self.s['reviews']['discovery_review']=rec['id']
 def validate(self,decision='PROCEED'):
  from discovery import validate
  return validate(self.p,self.j,self.s,decision)
 def test_null_historical_url_does_not_crash_novelty(self):
  self.s['prior_topics']=[{'primary_url':None,'topic':'Older publication'}]
  self.assertEqual(self.validate()['decision'],'PROCEED')
 def test_three_genuine_topics_pass(self):self.assertEqual(self.validate()['decision'],'PROCEED')
 def test_forged_source_receipt_fails(self):
  self.d['source_coverage'][0]['url']='https://invented.example';self.seal()
  with self.assertRaises(ValueError):self.validate()
 def test_duplicate_source_not_coverage(self):
  self.d['source_coverage']=[self.d['source_coverage'][0]]*12;self.seal()
  with self.assertRaises(ValueError):self.validate()
 def test_category_forgery_not_coverage(self):
  self.d['source_coverage'][0]['category']='research';atomic(self.p/'discovery.json',self.d)
  # Bind the modified discovery, but retain the independent original category judgement.
  old=self.j.get(self.s['reviews']['discovery_review']);old['artifact_hashes']['discovery.json']=digest(self.p/'discovery.json');review=self.j.put(old);self.s['reviews']['discovery_review']=review['id']
  author=self.j.get(self.s['authors']['discovery.json']);author['artifact_hashes']['discovery.json']=digest(self.p/'discovery.json');self.s['authors']['discovery.json']=self.j.put(author)['id']
  with self.assertRaises(ValueError):self.validate()
 def test_stale_candidate_fails(self):
  self.d['candidates'][0]['announced_at']='2026-11-22T12:00:00Z';self.seal()
  with self.assertRaises(ValueError):self.validate()
 def test_shortfall_needs_reason(self):
  self.d['candidates']=self.d['candidates'][:1];self.seal()
  with self.assertRaises(ValueError):self.validate()
 def test_shortfall_recorded_can_pass(self):
  self.d['candidates']=self.d['candidates'][:1];self.d['qualified_shortfall_reason']='SIMULATED: others stale';self.seal();self.validate()
 def test_no_go_requires_no_eligible_story(self):
  self.seal('NO_GO')
  with self.assertRaises(ValueError):self.validate('NO_GO')
 def test_no_go_broad_completed_empty_search(self):
  self.d['candidates']=[];self.seal('NO_GO');self.validate('NO_GO')

class EvidenceScopeTests(unittest.TestCase):
 setUp=GateTests.setUp
 add_review=GateTests.add_review
 def test_cover_code_author_cannot_review_cover(self):
  (self.p/'src/Cover.tsx').write_text('// SIMULATED')
  author=self.j.put({'kind':'artifact_author','actual_route':{'platform':'google','model':'gemini-3.5-flash-lite'},'artifact_hashes':{'src/Cover.tsx':digest(self.p/'src/Cover.tsx')}});self.s['authors']['src/Cover.tsx']=author['id']
  with self.assertRaises(ValueError):self.g.local_release()
 def test_cover_author_outside_src_cannot_review_own_work(self):
  f=self.p/'thumbnail-design/Cover.tsx';f.parent.mkdir();f.write_text('// SYNTHETIC TEST')
  author=self.j.put({'kind':'artifact_author','actual_route':{'platform':'google','model':'gemini-3.5-flash-lite'},'artifact_hashes':{'thumbnail-design/Cover.tsx':digest(f)}});self.s['authors']['thumbnail-design/Cover.tsx']=author['id']
  with self.assertRaises(ValueError):self.g.local_release()
 def test_visual_repair_does_not_invalidate_voice(self):
  ops=Operations(self.p,self.j,None,self.s,lambda:None);ops.record('voice',['narration.txt','narration.mp3'])
  (self.p/'src/index.tsx').write_text('// changed graphic')
  self.g.tool('voice',['narration.txt','narration.mp3'])
 def test_additional_reviewed_source_change_invalidates_review(self):
  (self.p/'primary.txt').write_text('old');r=self.j.get(self.s['reviews']['script_review']);self.add_review('script_review',json.loads(r['content']),list(r['artifact_hashes'])+['primary.txt'])
  (self.p/'primary.txt').write_text('changed')
  with self.assertRaises(ValueError):self.g.pre_voice()

class PlannerProtocolTests(unittest.TestCase):
 def test_single_action_wrapper(self):self.assertEqual(controller.planner_reply({'content':'[{"action":"finish"}]'}),{'action':'finish'})
 def test_two_actions_not_executed(self):
  with self.assertRaises(ValueError):controller.planner_reply({'content':'[{"action":"finish"},{"action":"publish"}]'})
 def test_nested_params(self):self.assertEqual(controller.planner_reply({'content':'{"action":"read","params":{"path":"brief.json"}}'})['path'],'brief.json')
 def test_duplicate_params_rejected(self):
  with self.assertRaises(ValueError):controller.planner_reply({'content':'{"action":"read","path":"brief.json","params":{"path":"other.json"}}'})
 def test_nested_action_override_rejected(self):
  with self.assertRaises(ValueError):controller.planner_reply({'content':'{"action":"read","params":{"action":"publish"}}'})


class PublicCheckoutTests(unittest.TestCase):
 def test_fixture_initializes_empty_checkout_without_publication(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory)/'checkout';root.mkdir()
   with patch.object(controller,'ROOT',root),patch.object(controller,'STATE_ROOT',Path(directory)/'private-state'):
    state=controller.init(preview=True,fixture=True)
   project=Path(state['project'])
   self.assertTrue(project.is_relative_to(root/'reels'))
   self.assertTrue((project/'fixture.json').is_file())
   request=json.loads((project/'publish-request.json').read_text())
   self.assertIs(request['publish'],False)
   self.assertIs(request['preview'],True)

if __name__=='__main__':unittest.main()
