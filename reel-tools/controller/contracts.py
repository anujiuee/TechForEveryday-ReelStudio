"""Syntax and handoff contracts only. Quality verdicts are never retried for a better score."""
import json,subprocess
from production_policy import validate_duration
from transport import parsed_reply

def file_text(record):
    text=record['content'].strip()
    if text.startswith('```'):
        text=text.split('\n',1)[1].rsplit('```',1)[0].strip()
    if not text:raise ValueError('Empty artifact')
    return text

def artifact(record, name, ops):
    text=file_text(record)
    if len(text)>32000:raise ValueError('Split large artifact outputs into bounded components')
    if name.endswith('.tsx'):
        if len(text.splitlines())>260:raise ValueError('Split code into bounded components under 260 lines')
        from operations import NODE,RUNTIME
        script="const fs=require('fs');const {createRequire}=require('module');const r=createRequire("+json.dumps(str(RUNTIME.parent/'package.json'))+");try{r('@babel/parser').parse(fs.readFileSync(0,'utf8'),{sourceType:'module',plugins:['typescript','jsx']});}catch(e){process.stderr.write(e.message);process.exit(1)}"
        result=subprocess.run([str(NODE),'-e',script],input=text,capture_output=True,text=True,timeout=10)
        if result.returncode:raise ValueError('TSX syntax invalid: '+result.stderr[:250])
    if name.endswith('.json'):
        value=json.loads(text)
        if name in ['src/captions.json','src/timeline.json']:
            if not isinstance(value,list) or not value:raise ValueError('Nonempty timing array required')
        elif not isinstance(value,dict):raise ValueError('Artifact must be a JSON object')
        if name=='brief.json':
            for key in ['topic','primary_url','duration_reason']:
                if not isinstance(value.get(key),str) or not value[key].strip():raise ValueError('Brief needs '+key)
            validate_duration(value.get('target_duration_seconds'),value)
        if name=='discovery.json':
            for key,kind in [('window',dict),('source_coverage',list),('candidates',list),('selected',dict)]:
                if not isinstance(value.get(key),kind):raise ValueError('Discovery needs '+key)
            from discovery import timestamp
            if any(timestamp(value['window'].get(k))!=timestamp(ops.s['window'][k]) for k in ['start','end']):raise ValueError('Discovery must preserve actual window')
            known=set(ops.s.get('retrievals',[]))
            if any(x.get('retrieval_id') not in known for x in value['source_coverage']):raise ValueError('Invented retrieval')
        if name in ['storyboard.json','on_screen_text.json']:
            scenes=value.get('scenes')
            if not isinstance(scenes,list) or not scenes or any(not isinstance(s,dict) or not isinstance(s.get('id'),str) for s in scenes):raise ValueError('Nonempty scenes with IDs required')
            if len({s['id'] for s in scenes})!=len(scenes):raise ValueError('Duplicate scene ID')
            if name=='storyboard.json':
                if any(not isinstance(s.get('narration'),str) or not s['narration'].strip() for s in scenes):raise ValueError('Each scene needs canonical narration')
                if ' '.join(s['narration'] for s in scenes).split()!=ops.path('narration.txt').read_text().split():raise ValueError('Scene narration must concatenate exactly')
            else:
                board=json.loads(ops.path('storyboard.json').read_text())
                if [s['id'] for s in scenes]!=[s['id'] for s in board['scenes']]:raise ValueError('Scene IDs must match storyboard order')
                if any(not isinstance(s.get('texts'),list) or not s['texts'] or any(not isinstance(t,str) or not t.strip() for t in s['texts']) for s in scenes):raise ValueError('Explicit scene texts required')
    return text

def review(record, role, project=None):
    value=parsed_reply(record)
    # A valid REVISE/UNSUPPORTED is evidence, never grounds for route/score shopping.
    if value.get('verdict') not in ['PASS','APPROVED','REVISE','UNSUPPORTED','FAIL','BLOCKED'] and role!='script_review':raise ValueError('Explicit review verdict required')
    if role=='discovery_review' and value.get('verdict') in ['PASS','APPROVED']:
        if value.get('decision') not in ['PROCEED','NO_GO','DISCOVERY_BLOCKED'] or not isinstance(value.get('source_categories'),dict):raise ValueError('Discovery PASS needs decision and receipt-keyed source_categories')
    if role=='script_review':
        for name in ['factual_review','retention_review','packaging_review']:
            if not isinstance(value.get(name),dict) or value[name].get('verdict') not in ['PASS','APPROVED','REVISE','FAIL','BLOCKED','UNSUPPORTED']:raise ValueError('Review section missing: '+name)
    if role=='script_review' and project is not None:
        from quality import script_review_evidence
        script_review_evidence(value,project)
    return value

def output_contract(name):
    return {
      'discovery.json':{'window':{'start':'exact state.window.start','end':'exact state.window.end'},'source_coverage':[{'category':'models|apps|open_source|research (verify actual content)','url':'actual retrieved URL','retrieval_id':'actual receipt ID'}],'candidates':[{'topic':'distinct announcement','primary_url':'verified original URL','announced_at':'original timezone-aware timestamp','eligible':'boolean','reason':'evidence, availability, novelty and viewer value'}],'selected':{'primary_url':'eligible winner URL; empty object only for completed NO_GO'},'qualified_shortfall_reason':'required if fewer than three eligible distinct topics; never fabricate'},
      'brief.json':{'topic':'selected distinct announcement','primary_url':'same selected original URL','target_duration_seconds':'finite number from30to<90; honor tighter brief cap','duration_reason':'why this duration earns the explanation','content_type':'ai_update','viewer':'general tech-curious viewer unless user specifies','hook':'truthful delivered promise','payoff':'useful causal takeaway','availability':'verified who can use it and limitations'},
      'storyboard.json':{'scenes':[{'id':'unique scene ID','narration':'exact contiguous canonical words; concatenated scenes MUST equal narration.txt','visual':'causal state changes and readable holds','motion':'narration-driven entrance/change/payoff/exit','texts':['exact intended labels']}]},
      'on_screen_text.json':{'scenes':[{'id':'same ID in storyboard order','texts':['every exact essential visible label/value; captions checked separately']}]},
      'project.json':{'fps':30,'durationInFrames':'actual measured voice timing; preserve after voice helper','audio':'narration.mp3 after voice','autoDuration':False},
    }.get(name, 'Return ONLY the requested file. TSX must parse, use real installed imports/fonts, register Reel and CoverB in src/index.tsx. Text must preserve verified qualifiers; use no invented facts, dates, timestamps or approvals.')

def review_contract(role):
    verdict="exactly PASS, REVISE, FAIL, BLOCKED or UNSUPPORTED; never narrative or PROCEED in verdict"
    base={'verdict':verdict,'required_repairs':['outstanding concrete repairs only; use empty JSON array [] when none']}
    if role=='discovery_review':return {**base,'mandatory_discovery_rules':__import__('production_policy').policy()['discovery'],'decision':'PROCEED|NO_GO|DISCOVERY_BLOCKED','comparison':'independent comparison of actual candidates','selected_rationale':'evidence-grounded rationale','source_categories':{'ACTUAL_RETRIEVAL_RECEIPT_ID':'models|apps|open_source|research; classify each actual retrieved source independently'}}
    if role=='script_review':
        from production_policy import policy
        section={'verdict':verdict,'checks':[{'check':'exact required ID','status':'PASS|REVISE','evidence':{'file':'actual input filename','quote':'actual exact words','explanation':'specific evidence-grounded assessment'}}]}
        return {'script_sha256':'exact supplied hash','factual_review':section,'retention_review':section,'packaging_review':section,'retention_check_ids':policy()['story']['retention_checks'],'voice_allowed':'boolean; false with any outstanding repair','material_repairs':['outstanding repairs; [] when none']}
    if role=='av_review':return {**base,'received_modalities':['only genuinely received video/audio modalities'],'duration_seconds':'actual duration','complete_audio_transcript':'complete independently heard words; no expected transcript supplied','timestamped_visual_observations':['actual opening/middle/ending'],'hard_checks':{'check_name':'PASS|REVISE with at least three explicit independent checks'}}
    return {**base,'hard_checks':{'check_name':'PASS|REVISE with at least three explicit checks'},'category_scores':{'required_category':'actual score using unchanged shared rubric'},'overall_score':'actual score','observations':['actual received evidence; never invented listening or device checks'],'weights_percent':'for rubric_review use exact supplied seven canonical weights'}
