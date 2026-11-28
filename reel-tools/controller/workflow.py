"""Compact readiness and explicit next handoffs; never substitutes for approval."""
import json
from production_policy import policy

def readiness(ops):
    from store import digest
    from transport import parsed_reply
    exists=lambda n:ops.path(n).is_file()
    files=[n for n in policy()['delivery']['required_files'] if exists(n)]
    hints=[];recommended=None;mandatory=None;discovery_ok=False
    if not ops.s.get('retrievals'):
        hints=['Run source_scan then search varied queries and fetch primary articles. Never generate discovery from an empty context.']
    elif not exists('discovery.json'):
        hints=['Use the actual events/receipts in progress_packet. Fetch different promising primary event URLs not already retrieved, then generate discovery.json and brief.json. Do not reread/refetch the same source. Category hints are not verified classifications.']
    elif not exists('brief.json'):hints=['Generate ONLY brief.json from selected story in discovery.json: top-level topic, primary_url, target_duration_seconds and duration_reason. Do not copy the discovery schema.']
    elif not exists('sources.md'):hints=['Generate sources.md using brief.json, discovery.json and actual source receipts.']
    elif not ops.s.get('reviews',{}).get('discovery_review'):
        hints=['Execute the review action with role discovery_review now; there is no discovery_review.md guide. Repair actual rejected evidence; NO_GO requires completed broad discovery.'];recommended={'action':'review','role':'discovery_review'}
    else:
        order=['visual_direction.md','packaging.json','narration.txt','script.md','storyboard.json','on_screen_text.json']
        missing=[n for n in order if not exists(n)]
        if missing:hints=['Generate the next missing prerequisite: '+missing[0]+'. '+('Compare distinct pre-lock roughs using roughs/*.tsx.' if missing[0]=='narration.txt' else '')]
        elif not ops.s.get('tools',{}).get('voice'):hints=['Compare distinct roughs and render a pilot before voice. Use rights_preflight, independent script_review, then voice only after every gate passes.']
        elif not exists('src/captions.json') or not exists('src/timeline.json'):hints=['Run captions: this creates measured canonical captions AND timeline. Never generate fake timings.']
        elif not exists('src/index.tsx'):hints=['Generate one component at a time and src/index.tsx, registering Reel and CoverB. Read actual captions/timeline/project JSON. Generate supporting art with image(prompt_file,output=public/art.png).']
        elif not exists('video_master.mp4') or not exists('thumbnail.jpg'):hints=['Render Reel and still CoverB. On failure repair the component using the exact tool error and retry.']
        else:hints=['Complete inspect, bounds, proofs, cover_crops, av_review, visual_review, cover_review, rubric_review, final copy generation/copy_review, then publish, wait_publication, verify_platforms, platform_review, package, finish. Stale/failed checks require actual repairs, never grade shopping.']
    identifier=ops.s.get('reviews',{}).get('discovery_review')
    if identifier:
        from transport import parsed_reply
        from store import digest
        rec=ops.j.get(identifier);reply=parsed_reply(rec)
        stale=any(not ops.path(n).is_file() or digest(ops.path(n))!=h for n,h in rec.get('artifact_hashes',{}).items())
        if stale:
            hints=['Discovery inputs changed: execute review(role=discovery_review) on the current files.'];recommended={'action':'review','role':'discovery_review'}
        elif reply.get('verdict')!='PASS' or reply.get('decision')!='PROCEED' or reply.get('required_repairs'):
            hints=['Independent discovery has not approved production. Repair its actual evidence/artifact defects or complete a valid NO_GO; never advance to creative work or shop for a new grade.']
            recommended=None
        else:
            from discovery import validate
            try:validate(ops.p,ops.j,ops.s,'PROCEED')
            except Exception as exc:
                hints=['Local discovery hard check failed despite the review label: '+str(exc)+'; repair the actual artifact/evidence and obtain a fresh review before creative work.'];recommended=None
            else:discovery_ok=True
    if exists('discovery.json'):
        from discovery import coverage_preflight
        try:coverage_preflight(ops.p,ops.j,ops.s)
        except Exception as exc:
            discovery_ok=False;reason=str(exc)
            mandatory={'action':'generate','kind':'writing','output':'discovery.json','task':'Repair ONLY receipt-backed source coverage in the existing discovery.json; preserve actual verified candidates, selected story, exact window and qualifiers. '+reason+' Include all required categories from actual evidence. Use the complete existing file and signed feedback supplied automatically. Do not reduce the source list to one per candidate/category.','context_files':['discovery.json'],'max_tokens':4000}
            hints=['Repair the measured source coverage before independent review: '+reason];recommended=mandatory
            if len(ops.s.get('retrievals',[]))<policy()['discovery']['minimum_sources']:
                mandatory=None;recommended=None;hints=['Acquire more actual sources with varied search/fetch before regenerating discovery: '+reason]
    # Never ask the planner to repeat voice against a missing/stale/invalid approval.
    if discovery_ok and not ops.s.get('tools',{}).get('voice') and all(exists(n) for n in ['narration.txt','script.md','storyboard.json','on_screen_text.json','visual_direction.md','packaging.json','sources.md','brief.json']) and mandatory is None:
        from quality import SCRIPT_INPUTS,script_review_evidence
        from production_policy import policy_hash
        script_id=ops.s.get('reviews',{}).get('script_review')
        need_review=not script_id;why='Independent script review is required before voice'
        if script_id:
            rec=ops.j.get(script_id);reply=parsed_reply(rec)
            stale=rec.get('policy_sha256')!=policy_hash() or any(rec.get('artifact_hashes',{}).get(n)!=digest(ops.path(n)) for n in SCRIPT_INPUTS)
            if stale:need_review=True;why='Script review is stale; review the exact current inputs'
            else:
                try:approved=script_review_evidence(reply,ops.p)
                except (ValueError,KeyError,TypeError) as exc:need_review=True;why='Invalid claimed script approval needs independent reviewer fallback: '+str(exc)
                else:
                    if not approved:
                        hints=['The independent script review requires actual asset repair; use its signed feedback. Do not retry voice or shop for a different grade.'];mandatory={'action':'repair_review','role':'script_review'};recommended=mandatory
                    else:
                        try:ops.g.rights()
                        except (ValueError,KeyError,OSError):mandatory={'action':'rights_preflight'};recommended=mandatory;hints=['Verify current saved configured voice commercial voice rights before spending credits.']
                        else:
                            try:ops.g.pre_voice()
                            except Exception as exc:
                                reason=str(exc);hints=['Repair the exact pre-voice prerequisite: '+reason];recommended=None
                                if 'Storyboard narration differs' in reason:mandatory={'action':'generate','kind':'writing','output':'storyboard.json','task':'Synchronize the existing storyboard scene narration with complete canonical narration.txt exactly, without changing narration. Preserve scene IDs and intended art direction where possible. Every canonical word must appear once in order. This is a real prerequisite repair, not a grade retry.','repair_of_review':script_id};recommended=mandatory
                                elif any(x in reason for x in ['Canonical text scenes differ','Canonical text needs','Canonical scene text']):mandatory={'action':'generate','kind':'writing','output':'on_screen_text.json','task':'Repair the existing intended text plan against current storyboard scene IDs and exact authored intended wording. Preserve user wording; never derive intentions from rendered detections.','repair_of_review':script_id};recommended=mandatory
                            else:
                                if ops.s.get('preview') is False:mandatory={'action':'voice'};recommended=mandatory;hints=['All actual pre-voice prerequisites pass; generate/reuse saved configured voice narration once.']
                                else:hints=['Unpublished preview is ready for further local pilots; voice/publication remain prohibited.'];recommended=None
        if need_review:mandatory={'action':'review','role':'script_review'};recommended=mandatory;hints=[why]
    if recommended and recommended.get('action')=='review':mandatory=recommended
    return {'existing_required_files':files,'next_handoffs':hints,'recommended_action':recommended,'mandatory_action':mandatory,'source_count':len(ops.s.get('retrievals',[])), 'search_count':len(ops.s.get('searches',[])), 'next_output':'discovery.json' if not exists('discovery.json') else 'brief.json' if not exists('brief.json') else 'sources.md' if not exists('sources.md') else None}

def require_acquisition(ops, output):
    if output not in ['brief.json','discovery.json']:return
    sources=ops.s.get('retrievals',[])
    if not sources:raise ValueError('DISCOVERY_BLOCKED: acquire actual sources with source_scan/search/fetch before synthesis')
    # Presence is not coverage/eligibility approval. Final independent validator remains authoritative.

def validate_discovery_before_production(ops, output):
    if output in ['brief.json','discovery.json','sources.md']:return
    if not ops.s.get('reviews',{}).get('discovery_review'):raise ValueError('TASK_CONTEXT_BLOCKED: run the independent review action with role discovery_review before creative production')
    from discovery import validate
    validate(ops.p,ops.j,ops.s,'PROCEED')
