"""Release decisions derive from private signed responses, never public PASS flags."""
import json
import math
import re
import sys
import time
from pathlib import Path
from store import atomic, digest
from transport import parsed_reply

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'reel-tools'))
from production_policy import policy, policy_hash, validate_duration, validate_text_plan
WEIGHTS = policy()['quality']['weights_percent']
ASSETS = ['video_master.mp4','thumbnail.jpg','narration.txt','subtitles.srt','instagram_caption.txt','youtube_title_description.txt','publish-request.json']

def normalized(text):
    return re.sub(r'[^a-z0-9]', '', text.lower())

def identity(record):
    route = record.get('actual_route') or {}
    if not route.get('platform') or not route.get('model'):
        raise ValueError('Actual creator/reviewer identity is missing')
    return route['platform'], route['model']

def assert_pass(reply, require_hard=False):
    if reply.get('verdict') not in ['PASS','APPROVED']:
        raise ValueError('Independent reviewer did not approve')
    if reply.get('required_repairs') or reply.get('material_repairs'):
        raise ValueError('Independent review requires repairs')
    if require_hard and (not isinstance(reply.get('hard_checks'),dict) or len(reply['hard_checks'])<3):
        raise ValueError('Explicit independent hard checks are missing')
    for value in (reply.get('hard_checks') or {}).values():
        status = value.get('status') if isinstance(value, dict) else value
        if status not in [True, 'PASS', 'Passed']:
            raise ValueError('Independent hard check did not pass')

class ReviewProtocolError(ValueError):
    """A claimed approval lacks a valid evidence/response contract, not a quality REVISE."""

SCRIPT_INPUTS=['narration.txt','brief.json','packaging.json','sources.md','script.md','storyboard.json','visual_direction.md','on_screen_text.json']

def quote_spans(project):
    def leaves(value):
        if isinstance(value,str):yield value
        elif isinstance(value,list):
            for v in value:yield from leaves(v)
        elif isinstance(value,dict):
            for v in value.values():yield from leaves(v)
    result={}
    for name in SCRIPT_INPUTS:
        raw=(Path(project)/name).read_text()
        values=list(leaves(json.loads(raw))) if name.endswith('.json') else re.split(r'(?<=[.!?])\s+|\n+',raw)
        result[name]=list(dict.fromkeys(x.strip()[:240] for x in values if len(normalized(x))>=8))[:12]
    return result

def script_review_evidence(reply,project):
    sections=[reply.get(n,{}) for n in ['factual_review','retention_review','packaging_review']]
    if reply.get('voice_allowed') is not True or reply.get('material_repairs') or reply.get('required_repairs') or any(p.get('verdict') not in ['PASS','APPROVED'] or p.get('required_repairs') or p.get('material_repairs') for p in sections):return False
    project=Path(project)
    if reply.get('script_sha256')!=digest(project/'narration.txt'):raise ReviewProtocolError('Exact script hash differs from the actual reviewed input')
    def strings(value):
        if isinstance(value,str):yield value
        elif isinstance(value,list):
            for v in value:yield from strings(v)
        elif isinstance(value,dict):
            for v in value.values():yield from strings(v)
    for section,minimum in [('factual_review',2),('retention_review',len(policy()['story']['retention_checks'])),('packaging_review',2)]:
        checks=reply[section].get('checks',[])
        if not isinstance(checks,list) or len(checks)<minimum or any(not isinstance(x,dict) or x.get('status')!='PASS' for x in checks):raise ReviewProtocolError('Explicit pre-voice checklist is incomplete: '+section)
        if section=='retention_review':
            ids=[x.get('check') for x in checks]
            if len(set(ids))!=len(ids) or set(ids)!=set(policy()['story']['retention_checks']):raise ReviewProtocolError('Every named storytelling check must pass exactly once')
        for check in checks:
            evidence=check.get('evidence',{})
            if not isinstance(evidence,dict) or evidence.get('file') not in SCRIPT_INPUTS or not isinstance(evidence.get('quote'),str) or len(normalized(evidence['quote']))<8 or not isinstance(evidence.get('explanation'),str) or len(evidence['explanation'].strip())<12:raise ReviewProtocolError('Concrete check evidence is missing: '+section+'/'+str(check.get('check')))
            name=evidence['file'];raw=(project/name).read_text();inputs=[raw]
            if name.endswith('.json'):
                inputs.extend(strings(json.loads(raw)))
            if not any(normalized(evidence['quote']) in normalized(text) for text in inputs):raise ReviewProtocolError('Review quote is absent from exact input: '+section+'/'+str(check.get('check'))+' file='+name+' quote='+repr(evidence['quote'][:220])+'. Quote only words actually present in that file; never relabel a source quote as narration.')
    return True

class Gates:
    def __init__(self, project, journal, state):
        self.project = Path(project).resolve()
        self.journal = journal
        self.state = state

    def path(self, name):
        path = (self.project / name).resolve()
        if not path.is_relative_to(self.project) or path.is_symlink():
            raise ValueError('Artifact path escapes project')
        return path

    def hashes(self, names):
        return {n:digest(self.path(n)) for n in names}

    def current(self, identifier, role, names):
        record = self.journal.get(identifier)
        if record.get('kind') != 'model' or record.get('role') != role:
            raise ValueError('Wrong independent receipt role')
        expected = self.hashes(names)
        if any(record.get('artifact_hashes', {}).get(n) != h for n,h in expected.items()):
            raise ValueError('Review does not bind current artifacts')
        if any(digest(self.path(n))!=h for n,h in record.get('artifact_hashes',{}).items()):
            raise ValueError('A reviewed source/proof changed')
        creator_id = self.state.get('authors', {}).get('narration.txt')
        if not creator_id:
            raise ValueError('Recorded script author is required')
        creator = self.journal.get(creator_id)
        if creator.get('artifact_hashes', {}).get('narration.txt') != digest(self.path('narration.txt')):
            raise ValueError('Script changed after recorded authorship')
        if identity(record) == identity(creator):
            raise ValueError('Creator cannot approve their own work')
        relevant=set(record.get('artifact_hashes',{}))
        if role in ['visual_review','cover_review','rubric_review','platform_review']:
            relevant.update(n for n in self.state.get('authors',{}) if n.endswith('.tsx'))
        for name in relevant:
            author_id=self.state.get('authors',{}).get(name)
            if author_id and identity(self.journal.get(author_id))==identity(record):
                raise ValueError('Artifact author cannot independently review their own output: '+name)
        return record, parsed_reply(record)

    def rights(self):
        rec = self.journal.get(self.state.get('rights_receipt', ''))
        if rec.get('kind') != 'operator_rights' or rec.get('plan') not in ['Creator','Starter','Pro','Scale','Business','Enterprise']:
            raise ValueError('Commercial voice rights have not been verified')
        if rec.get('expires_at', 0) < time.time() or not rec.get('evidence_sha256'):
            raise ValueError('Voice rights verification is missing or expired')
        return rec

    def pre_voice(self):
        from discovery import validate
        validate(self.project,self.journal,self.state,'PROCEED')
        names = ['narration.txt','brief.json','packaging.json','sources.md','script.md','storyboard.json','visual_direction.md','on_screen_text.json']
        record, reply = self.current(self.state.get('reviews', {}).get('script_review',''), 'script_review', names)
        if reply.get('script_sha256') != digest(self.path('narration.txt')) or reply.get('voice_allowed') is not True:
            raise ValueError('Exact script has not been approved for voice')
        if record.get('policy_sha256')!=policy_hash():raise ValueError('Pre-voice review predates current production policy')
        if not script_review_evidence(reply,self.project):raise ValueError('Independent script review requires actual material repair before voice')
        if reply.get('material_repairs') or reply.get('required_repairs'):
            raise ValueError('Pre-voice material repair remains')
        brief = json.loads(self.path('brief.json').read_text())
        target = float(brief['target_duration_seconds'])
        if not isinstance(brief.get('duration_reason'),str) or not brief['duration_reason'].strip():
            raise ValueError('Unsupported or unjustified duration path; do not pad/rush')
        validate_duration(target,brief)
        board=json.loads(self.path('storyboard.json').read_text())
        words=[word for scene in board.get('scenes',[]) for word in str(scene.get('narration','')).split()]
        if words!=self.path('narration.txt').read_text().split():raise ValueError('Storyboard narration differs from canonical narration; repair storyboard.json before voice')
        validate_text_plan(self.project)
        self.rights()
        return record

    def tool(self, operation, names):
        identifier = self.state.get('tools', {}).get(operation)
        record = self.journal.get(identifier or '')
        if record.get('kind') != 'tool' or record.get('operation') != operation or not record.get('success'):
            raise ValueError('Measured tool evidence is missing: '+operation)
        if not set(names).issubset(record.get('artifact_hashes',{})) or any(record.get('artifact_hashes',{}).get(n) != h for n,h in self.hashes(list(record.get('artifact_hashes',{}))).items()):
            raise ValueError('Measured evidence is stale: '+operation)
        return record

    def local_release(self):
        self.pre_voice()
        if self.state.get('preview') is not False:
            raise ValueError('Preview jobs cannot authorize voice/publication')
        voice = self.tool('voice', ['narration.txt','narration.mp3'])
        prior=self.journal.get(voice.get('pre_voice_receipt',''))
        if prior.get('role')!='script_review' or prior.get('artifact_hashes',{}).get('narration.txt')!=digest(self.path('narration.txt')) or prior.get('at',0)>voice.get('at',float('inf')):
            raise ValueError('Exact-script approval did not precede voice spending')
        if voice.get('voice_id') != policy()['voice']['voice_id']:
            raise ValueError('Wrong voice')
        self.tool('captions',['narration.txt','narration.mp3','subtitles.srt','src/captions.json'])
        self.tool('inspect', ['video_master.mp4','narration.txt','subtitles.srt'])
        self.tool('bounds', ['video_master.mp4','src/index.tsx','project.json','on_screen_text.json','evidence/text-integrity.json','evidence/detected_on_screen_text.json'])
        text_comparison=json.loads(self.path('evidence/text-integrity.json').read_text())
        if text_comparison.get('status')!='PASS' or text_comparison.get('canonical_sha256')!=digest(self.path('on_screen_text.json')):raise ValueError('Canonical text integrity did not pass')
        self.tool('proofs', ['video_master.mp4'])
        self.tool('cover_crops', ['thumbnail.jpg'])
        _,copy_review=self.current(self.state.get('reviews',{}).get('copy_review',''),'copy_review',['instagram_caption.txt','youtube_title_description.txt','narration.txt','sources.md'])
        assert_pass(copy_review,True)
        copy=self.path('youtube_title_description.txt').read_text().strip();title,_,description=copy.partition('\n')
        if not 1<=len(title)<=100 or len(description.encode())>5000 or '<' in copy or '>' in copy or len(self.path('instagram_caption.txt').read_text())>2200:
            raise ValueError('Public copy is incompatible with official API limits')
        review_ids = self.state.get('reviews', {})
        av, av_reply = self.current(review_ids.get('av_review',''), 'av_review', ['video_master.mp4','narration.txt'])
        video_hash = digest(self.path('video_master.mp4'))
        if not any(x.get('mime')=='video/mp4' and x.get('sha256')==video_hash for x in av.get('media', [])):
            raise ValueError('Full actual MP4 was not sent to AV reviewer')
        modalities = av_reply.get('received_modalities', [])
        if set(modalities) != {'video','audio'}:
            raise ValueError('Complete video/audio reception is unverified')
        if normalized(av_reply.get('complete_audio_transcript','')) != normalized(self.path('narration.txt').read_text()):
            raise ValueError('Blind full audio transcript does not match canonical narration')
        assert_pass(av_reply,True)
        for role, required in [('visual_review',['video_master.mp4']),('cover_review',['thumbnail.jpg'])]:
            rec, reply = self.current(review_ids.get(role,''), role, required)
            assert_pass(reply,True)
            scores = reply.get('category_scores', {})
            if not scores or any(not isinstance(x,(int,float)) or not math.isfinite(x) or not policy()['quality']['category_minimum']<=x<=10 for x in scores.values()) or float(reply.get('overall_score',0))<=policy()['quality']['overall_strictly_above']:
                raise ValueError('Final visual/cover quality gate did not pass')
            images = [x for x in rec.get('media',[]) if x.get('mime','').startswith('image/')]
            if not images:
                raise ValueError('Reviewer received no actual images')
            if role=='cover_review':
                if len(images)<4 or not any(x['sha256']==digest(self.path('thumbnail.jpg')) for x in images):
                    raise ValueError('Current cover and actual crop proofs were not reviewed')
        rubric, reply = self.current(review_ids.get('rubric_review',''), 'rubric_review', ['video_master.mp4','thumbnail.jpg','narration.txt'])
        assert_pass(reply,True)
        if not any(x.get('mime')=='video/mp4' and x.get('sha256')==video_hash for x in rubric.get('media',[])):
            raise ValueError('Final rubric did not receive actual master')
        scores = reply.get('category_scores',{})
        if set(scores) != set(WEIGHTS) or any(not isinstance(x,(int,float)) or not math.isfinite(x) or not policy()['quality']['category_minimum']<=x<=10 for x in scores.values()):
            raise ValueError('All seven canonical categories must pass')
        if reply.get('weights_percent') != WEIGHTS:
            raise ValueError('Rubric weights were changed')
        weighted = sum(scores[k]*v/100 for k,v in WEIGHTS.items())
        if round(weighted,1)<=policy()['quality']['overall_strictly_above']:
            raise ValueError('Weighted quality must be strictly above9')
        return scores, weighted

    def approve(self, probe=True):
        scores, weighted = self.local_release()
        request_path = self.path('publish-request.json')
        request = json.loads(request_path.read_text())
        if request.get('preview') is True or not request.get('publish'):
            raise ValueError('Production opt-in is missing')
        evidence_dir = self.project/'evidence/controller';evidence_dir.mkdir(parents=True,exist_ok=True)
        for role, identifier in self.state['reviews'].items():
            atomic(evidence_dir/(role+'.json'), self.journal.get(identifier))
        atomic(evidence_dir/'voice_rights.json',self.rights())
        evidence = {'facts_verified':'script_review','script_review':'script_review','canonical_captions':'av_review','visual_review':'visual_review','audio_review':'av_review','safe_area_review':'visual_review','rights_review':'voice_rights'}
        receipt={'approved':True,'score':round(weighted,1),'category_scores':scores,'weights_percent':WEIGHTS,'weighted_score_unrounded':weighted,'checks':{k:True for k in evidence},'evidence':{k:'evidence/controller/'+v+'.json' for k,v in evidence.items()},'sha256':self.hashes(ASSETS),'scope':'Independent actual-media AI review; human listening/physical-phone remain unassessed.'}
        target=self.path('release-qa.json');previous=target.read_bytes() if target.exists() else None
        atomic(target, receipt)
        try:
            sys.path.insert(0,str(ROOT/'reel-tools/publishing'))
            from common import validate_release
            validate_release(self.project, probe=probe)
        except Exception:
            if previous is None:target.unlink(missing_ok=True)
            else:target.write_bytes(previous)
            raise
        return receipt
