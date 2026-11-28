"""Stage-specific, hash-bound worker inputs; critical files are never truncated."""
import json
from pathlib import Path
from production_policy import policy, policy_hash, ROOT
from store import digest

def stage_for(output, kind='writing'):
    if output.endswith('.prompt.txt'):return 'art_direction'
    if output.startswith('roughs/') and output.endswith('.tsx'):return 'rough_code'
    if output.endswith('.tsx') or kind=='code':return 'code'
    if output=='brief.json':return 'brief'
    if output.startswith('discovery'):return 'discovery'
    return {'sources.md':'research','visual_direction.md':'art_direction','packaging.json':'packaging',
            'narration.txt':'script','script.md':'script','storyboard.json':'storyboard',
            'on_screen_text.json':'text_plan','instagram_caption.txt':'copy',
            'youtube_title_description.txt':'copy'}.get(output,'documentation')

def build_context(ops, action):
    rules=policy(); stage=stage_for(action['output'],action.get('kind','writing'))
    spec=rules['stages'][stage]; required=spec['required_files']
    missing=[n for n in required if not ops.path(n).is_file()]
    if missing:raise ValueError('TASK_CONTEXT_BLOCKED: '+stage+' needs '+', '.join(missing))
    provided=[];omitted=[];parts=[];hashes={}
    def add(name, required_input, limit=None):
        f=ops.path(name)
        if not f.is_file():
            omitted.append({'file':name,'reason':'optional file missing'});return
        raw=f.read_text();text=raw
        if f.suffix=='.json':text=json.dumps(json.loads(raw),separators=(',',':'),ensure_ascii=False)
        sent=text if limit is None else text[:limit]
        hashes[name]=digest(f);provided.append({'file':name,'sha256':hashes[name],'required':required_input,'characters':len(text),'sent_characters':len(sent)})
        if len(sent)<len(text):omitted.append({'file':name,'reason':'optional excerpt','omitted_characters':len(text)-len(sent)})
        parts.append('FILE '+name+'\n'+sent)
    for name in required:add(name,True)
    if ops.path(action['output']).is_file() and action['output'] not in hashes:add(action['output'],True)
    for name in dict.fromkeys(action.get('context_files',[])):
        if name not in hashes:add(name,False,rules['worker_context']['optional_file_limit'])
    guide=ROOT/spec['guide'];guide_text=guide.read_text();limit=rules['worker_context']['guide_excerpt_limit']
    if len(guide_text)>limit:omitted.append({'file':spec['guide'],'reason':'guide excerpt; complete mandatory stage checklist supplied','omitted_characters':len(guide_text)-limit})
    snapshot={k:ops.s.get(k) for k in ['brief','window','prior_topics']}
    from contracts import output_contract
    header={'output':action['output'],'output_contract':output_contract(action['output']),'stage':stage,'policy_sha256':policy_hash(),'checks':spec['checks'],
            'discovery_rules':rules['discovery'],'routing':rules['routing'],'voice':rules['voice'],'duration':rules['duration'],
            'creative':rules['creative'],'captions':rules['captions'],
            'safe_areas':rules['video'],'story_checks':rules['story']['retention_checks'],
            'text_contract':rules['text_integrity'] if stage in ['text_plan','code','rough_code'] else None,
            'actual_brief_and_window':snapshot}
    feedback_roles={'discovery','brief','research'}
    from transport import parsed_reply
    for role,identifier in ops.s.get('reviews',{}).items():
        relevant=(role=='discovery_review' and stage in feedback_roles) or (role=='script_review' and stage in ['script','packaging','storyboard','text_plan','art_direction']) or (role in ['visual_review','cover_review','rubric_review'] and stage in ['code','rough_code','art_direction','packaging']) or (role=='copy_review' and stage=='copy')
        if relevant:
            record=ops.j.get(identifier);review=parsed_reply(record)
            header.setdefault('repair_feedback',[]).append({'role':role,'receipt':identifier,'input_hashes':record.get('artifact_hashes',{}),'review':review,'scope':'Prior signed feedback for repair, not approval of modified artifacts'})
    last=ops.s.get('last_result') or {}
    if last.get('success') is False:header['last_tool_error']={k:last.get(k) for k in ['action','error']}
    # Include actual retrieval metadata for discovery/research, with honest excerpt limits.
    if stage in ['discovery','brief','research']:
        from discovery import timestamp,readable
        lo=timestamp(ops.s['window']['start']);hi=timestamp(ops.s['window']['end'])
        selected=None
        if stage in ['brief','research']:
            plan_file=ops.path('brief.json' if stage=='research' else 'discovery.json')
            if plan_file.is_file():
                plan=json.loads(plan_file.read_text());selected=plan.get('primary_url') or plan.get('selected',{}).get('primary_url')
        selected_received=False
        if ops.path('evidence/source-scan.json').is_file():add('evidence/source-scan.json',False,5000)
        for index,identifier in enumerate(ops.s.get('retrievals',[])):
            r=ops.j.get(identifier);f=ops.path(r['file'])
            if digest(f)!=r['sha256']:raise ValueError('Retrieved source changed')
            ev=[e for e in r.get('events',[]) if lo<=timestamp(e['timestamp'])<=hi]
            header.setdefault('retrieved_sources',[]).append({k:r.get(k) for k in ['id','url','file','sha256'] } | {'events_in_window':ev[:8]})
            if len(ev)>8:omitted.append({'file':r['file'],'reason':'optional event list excerpt','omitted_events':len(ev)-8})
            primary=bool(selected and any(u.rstrip('/')==selected.rstrip('/') for u in [r['url'],*(r.get('redirect_chain') or [])]))
            if primary:
                selected_received=True
                if r['file'] in hashes:
                    i=next(i for i,x in enumerate(provided) if x['file']==r['file'])
                    full=readable(f.read_bytes());provided[i].update(required=True,characters=len(full),sent_characters=len(full));parts[i]='PRIMARY SOURCE '+r['file']+'\n'+full
            if r['file'] not in hashes:
                text=readable(f.read_bytes());sent=text if primary else text[:500]
                hashes[r['file']]=digest(f);provided.append({'file':r['file'],'sha256':hashes[r['file']],'required':primary,'characters':len(text),'sent_characters':len(sent)})
                parts.append('SOURCE EXCERPT '+r['file']+'\n'+sent)
                if len(sent)<len(text):omitted.append({'file':r['file'],'reason':'optional readable source excerpt; fetch/read primary article for claims','omitted_characters':len(text)-len(sent)})
    if stage in ['brief','research'] and selected and not selected_received:raise ValueError('TASK_CONTEXT_BLOCKED: fetch the selected primary URL before writing its brief/research')
    def assemble():
        return action['task']+'\nSTAGE CONTRACT\n'+json.dumps(header,ensure_ascii=False)+'\nGUIDE EXCERPT '+spec['guide']+'\n'+guide_text[:limit]+'\n\n'+'\n\n'.join(x for x in parts if x)+'\nOMITTED CONTEXT\n'+json.dumps(omitted)
    maximum=rules['worker_context']['maximum_characters'];prompt=assemble()
    # Optional excerpts must not crowd out mandatory canonical inputs. Every omission is explicit.
    optional=sorted((i for i,x in enumerate(provided) if not x['required']),key=lambda i:len(parts[i]),reverse=True)
    for i in optional:
        if len(prompt)<=maximum:break
        omitted.append({'file':provided[i]['file'],'reason':'optional excerpt omitted to fit mandatory context','omitted_characters':provided[i]['sent_characters']})
        provided[i]['sent_characters']=0;parts[i]='';prompt=assemble()
    if len(prompt)>maximum:
        # Event lists are optional retrieval metadata, never canonical production text.
        for source in header.get('retrieved_sources',[]):
            events=source.get('events_in_window',[])
            if len(events)>2:
                omitted.append({'file':source['file'],'reason':'optional event metadata excerpt; full source remains readable','omitted_events':len(events)-2})
                source['events_in_window']=events[:2]
        prompt=assemble()
    if len(prompt)>maximum:
        raise ValueError('TASK_CONTEXT_BLOCKED: full critical context exceeds budget; split the task or supply compact approved facts, never truncate canonical inputs')
    return prompt,hashes,{'stage':stage,'policy_sha256':policy_hash(),'provided':provided,'omitted':omitted,'characters':len(prompt)}
