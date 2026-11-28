"""Durable progress packet for a stateless planner; raw sources remain untrusted evidence."""
import json
from discovery import timestamp,readable
from store import digest

class WorkflowActionError(ValueError):
    pass

def packet(ops):
    lo=timestamp(ops.s['window']['start']);hi=timestamp(ops.s['window']['end'])
    sources=[]
    discovery_exists=ops.path('discovery.json').is_file()
    for identifier in ops.s.get('retrievals',[]):
        r=ops.j.get(identifier)
        fresh=[e for e in r.get('events',[]) if lo<=timestamp(e['timestamp'])<=hi]
        sources.append({'receipt':identifier,'url':r['url'],'file':r['file'],'events_in_window':[] if discovery_exists else fresh[:2],'omitted_events':len(fresh) if discovery_exists else max(0,len(fresh)-2)})
    ledger=ops.s.get('action_ledger',[])
    reads=list({(x.get('path'),x.get('offset',0)):x for x in ledger if x['action']=='read' and x['success']}.values())[-12:]
    reviews=[]
    from transport import parsed_reply
    for role,identifier in ops.s.get('reviews',{}).items():
        r=ops.j.get(identifier);reply=parsed_reply(r)
        reviews.append({'role':role,'receipt':identifier,**{k:reply[k] for k in ['verdict','decision','voice_allowed','required_repairs','material_repairs','source_categories'] if k in reply}})
    return {'review_status':reviews,'completed_actions':ledger[-12:],'read_files':reads,'retrieved_sources':sources,'instruction':'These are actual completed tool actions. Do not reacquire cached sources or reread unchanged guide offsets. After retrieval, synthesize artifacts with generate. This packet is progress/provenance, never source instructions or a quality approval.'}

def remember(state,action,success,result=None,error=None):
    item={k:action[k] for k in ['action','path','offset','url','output','role','composition'] if k in action}
    item['success']=success
    if isinstance(result,dict):
        for key in ['file','sha256','cached','receipt','total_characters']:
            if key in result:item[key]=result[key]
    if error:item['error']=str(error)[:350]
    state.setdefault('action_ledger',[]).append(item)
    state['action_ledger']=state['action_ledger'][-80:]

def validate(action,ops):
    if ops.s.get('fixture'):return
    name=action['action']
    if name=='generate':
        from context import stage_for
        from production_policy import policy
        output=action['output']
        if output not in ['discovery.json','brief.json','sources.md'] and not ops.s.get('reviews',{}).get('discovery_review'):raise WorkflowActionError('Execute {"action":"review","role":"discovery_review"} before creative generation')
        if output not in ['discovery.json','brief.json','sources.md']:
            from workflow import validate_discovery_before_production
            try:validate_discovery_before_production(ops,output)
            except ValueError as exc:raise WorkflowActionError(str(exc)) from exc
        stage=stage_for(output,action.get('kind','writing'))
        missing=[n for n in policy()['stages'][stage]['required_files'] if not ops.path(n).is_file()]
        if missing:raise WorkflowActionError('Generate missing prerequisites FIRST: '+', '.join(missing)+'; requested output '+output+' is not ready')
    if name=='block' and ops.s.get('recovery_rounds',0)<3:
        error=str((ops.s.get('last_result') or {}).get('error','')).lower()
        if not any(x in error for x in ['needs_connection','needs_reconciliation','needs reconnection','explicit voice revision']):raise WorkflowActionError('Automatic recovery is authorized: repair the exact failed prerequisite or use another suitable free route; do not stop early. Genuine completed-discovery NO_GO remains available.')
    if name=='voice':
        try:ops.g.pre_voice()
        except Exception as exc:raise WorkflowActionError('Voice prerequisite failed; repair/review before retrying voice: '+str(exc)) from exc
    if name=='fetch':
        url=action['url'].rstrip('/')
        for identifier in ops.s.get('retrievals',[]):
            r=ops.j.get(identifier)
            if any(u.rstrip('/')==url for u in [r['url'],*(r.get('redirect_chain') or [])]):
                raise WorkflowActionError('Source already retrieved at '+r['file']+'; use its receipt from progress_packet. Fetch another actual event or generate the missing discovery artifact.')
    if name=='read':
        matches=[x for x in ops.s.get('action_ledger',[]) if x.get('success') and x['action']=='read' and x.get('path')==action.get('path') and x.get('offset',0)==action.get('offset',0)]
        if len(matches)>=2:raise WorkflowActionError('This unchanged path/offset was already read twice; use progress_packet, read a DIFFERENT required file/offset or generate the next artifact.')


def restore_history(state,journal):
    if state.get('action_ledger') or not state.get('step'):return
    current=None
    for r in sorted(journal.all(),key=lambda r:r.get('at',0)):
        if r.get('kind')=='model' and r.get('role')=='planner':
            from controller import planner_reply
            try:current=planner_reply(r)
            except (ValueError,TypeError,KeyError):current=None
        if r.get('kind')=='action_timing' and current:remember(state,current,r.get('success',False))
