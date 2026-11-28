import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from routes import candidates
from planner_context import validate,remember,packet
import test_reliability as fixtures
from test_controller import Opener
import test_controller as basefixtures
from transport import FreeRouterClient

class RouteRegistryTests(unittest.TestCase):
 def test_only_authorized_suitable_distinct_pins(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'inventory.json';p.write_text(json.dumps({'routes':[{'platform':'cloudflare','model':'@cf/mistralai/mistral-small-3.1-24b-instruct'},{'platform':'ovh','model':'DeepSeek-V4.1-Flash-1017'},{'platform':'cloudflare','model':'@cf/mistralai/mistral-small-3.1-24b-instruct'},{'platform':'groq','model':'meta-llama/llama-prompt-guard-2-22m'},{'platform':'aihorde','model':'Roleplay-1B'}]}))
   c=candidates('planner',p,catalog_path=Path(t)/'missing.db')
   self.assertEqual(len(c),2);self.assertEqual(len(c),len(set(c)));self.assertFalse(any(x.startswith('auto:') for x in c))
 def test_audio_video_does_not_admit_text_only_routes(self):
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'inventory.json';p.write_text(json.dumps({'routes':[{'platform':'cloudflare','model':'@cf/meta/llama-3.3-70b-instruct-fp8-fast'},{'platform':'google','model':'gemini-3.6-flash'}]}))
   self.assertEqual(candidates('av',p,catalog_path=Path(t)/'missing.db'),['google:gemini-3.6-flash'])

class ProgressTests(unittest.TestCase):
 setUp=fixtures.HandoffTests.setUp
 def test_cached_fetch_cannot_masquerade_as_progress(self):
  self.ops.store_source('https://example.com/article',b'<p>Actual source.</p>')
  with self.assertRaisesRegex(ValueError,'already retrieved'):validate({'action':'fetch','url':'https://example.com/article/'},self.ops)
 def test_history_survives_different_actions_and_keeps_offsets_distinct(self):
  for _ in range(2):
   remember(self.s,{'action':'read','path':'@guide/FAST-WORKFLOW.md'},True)
   remember(self.s,{'action':'fetch','url':'https://example.com'},True)
  with self.assertRaisesRegex(ValueError,'already read twice'):validate({'action':'read','path':'@guide/FAST-WORKFLOW.md'},self.ops)
  validate({'action':'read','path':'@guide/FAST-WORKFLOW.md','offset':6000},self.ops)
 def test_packet_contains_real_receipts_and_actions(self):
  r=self.ops.store_source('https://example.com/article',b'Actual source')
  remember(self.s,{'action':'fetch','url':'https://example.com/article'},True,r)
  p=packet(self.ops)
  self.assertEqual(p['retrieved_sources'][0]['receipt'],r['receipt']);self.assertEqual(p['completed_actions'][0]['action'],'fetch')
 def test_equivalent_utc_window_representation_is_valid(self):
  from contracts import artifact
  value={'window':{k:v.replace('Z','+00:00') for k,v in self.s['window'].items()},'source_coverage':[],'candidates':[],'selected':{}}
  artifact({'content':json.dumps(value)},'discovery.json',self.ops)
 def test_optional_metadata_can_fit_without_truncating_required_inputs(self):
  from context import build_context
  for i in range(20):
   r=self.ops.store_source('https://source'+str(i)+'.example/feed',b'<p>'+b'Source '*300+b'</p>')
   old=self.j.get(r['receipt']);old['events']=[{'url':'https://source'+str(i)+'.example/article-'+str(j)+'-long-title','timestamp':'2026-11-24T12:00:00Z','kind':'published_at','title':'Actual optional feed item '+('long '*20)} for j in range(8)]
   new=self.j.put(old);self.s['retrievals'][-1]=new['id']
  prompt,_,receipt=build_context(self.ops,{'output':'discovery.json','task':'TEST'})
  self.assertLessEqual(len(prompt),__import__('production_policy').policy()['worker_context']['maximum_characters']);self.assertTrue(any('optional' in x['reason'] for x in receipt['omitted']))
 def test_repair_automatically_receives_entire_existing_file(self):
  from context import build_context
  current=json.dumps({'window':self.s['window'],'source_coverage':[],'candidates':[],'selected':{}})
  (self.p/'discovery.json').write_text(current)
  prompt,hashes,receipt=build_context(self.ops,{'output':'discovery.json','task':'Repair categories'})
  self.assertIn('discovery.json',hashes);entry=next(x for x in receipt['provided'] if x['file']=='discovery.json');self.assertTrue(entry['required']);self.assertEqual(entry['characters'],entry['sent_characters'])
 def test_discovery_thresholds_are_explicit_to_creator_and_reviewer(self):
  from context import build_context
  from contracts import review_contract
  prompt,_,_=build_context(self.ops,{'output':'discovery.json','task':'Discovery'})
  self.assertIn('minimum_sources',prompt);self.assertIn('minimum_domains',prompt);self.assertIn('no_go_minimum_sources',prompt)
  rules=review_contract('discovery_review')['mandatory_discovery_rules'];self.assertEqual(rules['minimum_sources'],8);self.assertEqual(rules['minimum_domains'],4)
 def test_brief_requires_discovery_before_any_model_call(self):
  from context import build_context
  with self.assertRaisesRegex(ValueError,'brief needs discovery.json'):build_context(self.ops,{'output':'brief.json','task':'brief'})
 def test_discovery_review_preserves_primary_and_excerpts_unrelated_feed_history(self):
  from unittest.mock import Mock
  from production_policy import policy_hash
  from store import atomic
  atomic(self.p/'brief.json',{'primary_url':'https://primary.example/article'})
  atomic(self.p/'discovery.json',{'candidates':[{'primary_url':'https://primary.example/article'}]})
  (self.p/'sources.md').write_text('Verified fixture source notes')
  self.ops.store_source('https://primary.example/article',b'<main>COMPLETE PRIMARY TEXT</main>')
  for i in range(12):
   item=self.ops.store_source('https://source'+str(i)+'.example/feed',b'<main>'+b'Other source '*1000+b'</main>')
   old=self.j.get(item['receipt']);old['events']=[{'url':'https://source.example/item'+str(j),'timestamp':'2020-01-01T00:00:00Z','kind':'published_at'} for j in range(1000)]
   self.s['retrievals'][-1]=self.j.put(old)['id']
  coverage=[{'url':self.j.get(i)['url'],'retrieval_id':i,'category':['models','apps','open_source','research'][n%4]} for n,i in enumerate(self.s['retrievals'])]
  atomic(self.p/'discovery.json',{'candidates':[{'primary_url':'https://primary.example/article'}],'source_coverage':coverage})
  def request(role,messages,hashes,**kwargs):
   text=messages[-1]['content'][0]['text'];self.assertIn('COMPLETE PRIMARY TEXT',text);self.assertLess(len(text),110000);self.assertIn('omitted_unrelated_events',text)
   return self.j.put({'kind':'model','role':role,'finish_reason':'stop','policy_sha256':policy_hash(),'artifact_hashes':hashes,'actual_route':{'platform':'TEST','model':'TEST'},'content':json.dumps({'verdict':'REVISE','decision':'DISCOVERY_BLOCKED','required_repairs':['Actual fixture shortfall']})})
  self.ops.client.request.side_effect=request
  first=self.ops.review({'role':'discovery_review'});second=self.ops.review({'role':'discovery_review'})
  self.assertEqual(first['review']['verdict'],'REVISE');self.assertTrue(second['cached']);self.ops.client.request.assert_called_once()
 def test_source_read_returns_body_instead_of_html_head(self):
  r=self.ops.store_source('https://example.com',b'<html><script>garbage</script><p>Actual article.</p></html>')
  result=self.ops.dispatch({'action':'read','path':r['file']},None)
  self.assertEqual(result['text'],'Actual article.')

class StrictPinTests(unittest.TestCase):
 setUp=basefixtures.TransportTests.setUp
 client=basefixtures.TransportTests.client
 def test_wrong_underlying_route_cannot_be_credited_to_pin(self):
  self.result['_routed_via']={'platform':'kilo','model':'reflection/beam-free'}
  from store import atomic
  atomic(self.p/'inventory.json',{'routes':[{'platform':'groq','model':'qwen/qwen3.8-27b'},{'platform':'kilo','model':'reflection/beam-free'}]})
  with self.assertRaisesRegex(RuntimeError,'Pinned free route was not honored'):self.client(Opener(self.result)).request('planner',[],family='planner',model='groq:qwen/qwen3.8-27b')
 def test_planner_requests_json_mode(self):
  self.result['choices'][0]['message']['content']='{"action":"files"}'
  op=Opener(self.result);self.client(op).request('planner',[],family='planner',model='groq:qwen/qwen3.8-27b')
  self.assertEqual(json.loads(op.calls[0][0].data)['response_format'],{'type':'json_object'})

if __name__=='__main__':unittest.main()
