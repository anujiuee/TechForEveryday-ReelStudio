"""Export actual receipts and measured metadata, then enforce the shared delivery list."""
import json,time
from pathlib import Path
from production_policy import policy,policy_hash,validate_delivery
from store import atomic,digest
from transport import parsed_reply
from usage import summarize

def write_script_reviews(ops,record):
    reply=parsed_reply(record)
    for name,section in [('retention_review.md','retention_review'),('packaging_review.md','packaging_review')]:
        data={'receipt':record['id'],'reviewed_at':record.get('at'),'policy_sha256':record.get('policy_sha256'),'input_hashes':record.get('artifact_hashes',{}),'section':section,'review':reply.get(section)}
        text='# Independent pre-voice '+section.replace('_',' ')+'\n\n```json\n'+json.dumps(data,indent=2,ensure_ascii=False)+'\n```\n'
        target=ops.p/name
        if not target.exists() or target.read_text()!=text:target.write_text(text)

def prepare(ops):
    p=ops.p;records=ops.j.all();reviews={}
    for role,identifier in ops.s.get('reviews',{}).items():
        r=ops.j.get(identifier);reviews[role]={'receipt':identifier,'input_hashes':r.get('artifact_hashes',{}),'review':parsed_reply(r)}
    if 'script_review' not in reviews:raise ValueError('Delivery needs the actual independent script/retention/packaging receipt')
    exact=reviews['script_review']
    def report(name,title,data):
        (p/name).write_text('# '+title+'\n\nRecorded independent AI/tool evidence; no invented listening or device checks.\n\n```json\n'+json.dumps(data,indent=2,ensure_ascii=False)+'\n```\n')
    write_script_reviews(ops,ops.j.get(exact['receipt']))
    report('packaging_review.md','Provisional and final packaging reviews',{'script_receipt':exact['receipt'],'provisional':exact['review'].get('packaging_review'),'cover':reviews.get('cover_review'),'copy':reviews.get('copy_review')})
    report('qa_report.md','Actual review and tool receipts',{'policy_sha256':policy_hash(),'reviews':reviews,'tool_receipts':ops.s.get('tools',{}),'unassessed':['human listening','physical-phone playback'],'scope':'Actual per-role evidence, not a blanket production-quality claim.'})
    accounting=summarize(records)
    atomic(p/'model-provenance.json',{'records':records,'openai_api_calls_in_worker':accounting['openai_api_calls_in_worker'],'setup_chat_usage':'Separate from this worker','local_qwen_used':False})
    atomic(p/'model-usage.json',accounting)
    timing=[{k:r.get(k) for k in ['action','seconds','success','at']} for r in records if r.get('kind')=='action_timing']
    atomic(p/'timings.json',{'started_at':ops.s['created_at'],'measured_through_packaging_start':time.time(),'actions':timing,'model_seconds':sum(r.get('seconds',0) for r in records if r.get('kind')=='model')})
    from operations import RUNTIME,NODE
    versions={}
    for package in ['remotion','react','@remotion/renderer','@remotion/cli']:
        versions[package]=json.loads((RUNTIME/package/'package.json').read_text())['version']
    sources={str(f.relative_to(p)):digest(f) for f in p.rglob('*') if f.is_file() and not f.is_symlink() and not any(x in f.parts for x in ['node_modules','.sandbox-tmp','evidence']) and (f.relative_to(p).parts[0] in ['src','public','local-components','thumbnail-design','roughs'] or f.name in ['project.json','storyboard.json','on_screen_text.json'])}
    atomic(p/'editable-project.json',{'entrypoint':'src/index.tsx','project':'project.json','node':str(NODE),'runtime_versions':versions,'source_hashes':sources,'render':'npx remotion render src/index.tsx Reel video_master.mp4','cover':'npx remotion still src/index.tsx CoverB thumbnail.png','dependencies':'Install the exact recorded versions; credentials and node_modules are excluded.'})
    required=policy()['delivery']['required_files']+(policy()['delivery']['production_required_files'] if not ops.s.get('preview') else [])
    assets={n:digest(p/n) for n in required if n!='production_manifest.json' and (p/n).is_file()}
    brief=json.loads((p/'brief.json').read_text())
    atomic(p/'production_manifest.json',{'topic':brief.get('topic'),'policy_sha256':policy_hash(),'assets':assets,'editable_source_hashes':sources,'public_urls':ops.s.get('publication',{}),'timings_file':'timings.json','unassessed':['human listening','physical-phone playback']})
    return validate_delivery(p,production=not ops.s.get('preview'))
