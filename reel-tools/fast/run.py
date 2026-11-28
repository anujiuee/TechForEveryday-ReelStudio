#!/usr/bin/python3
"""Fast local production: short writer request, cached voice, fixed renderer, QA."""
import argparse, json, os, time, shutil, subprocess, hashlib, difflib, re, fcntl, sys
from pathlib import Path
from public_runtime import runtime_path
from draft import draft
from package import package
from review import review

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'reel-tools'))
from production_policy import validate_duration
NODE=Path(runtime_path('REEL_NODE'))
ENV={**os.environ,'PATH':str(NODE.parent)+':'+str(Path.home()/'.local/bin')+':/usr/local/bin:/usr/bin:/bin'}

def save(path,value):
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(value,indent=2)+'\n');temp.replace(path)

def run(project,name,args):
    with (project/'production.log').open('a') as log:
        subprocess.run([str(a) for a in args],cwd=ROOT,env=ENV,stdout=log,stderr=log,check=True)

def align(project,plan):
    asr=json.loads((project/'asr.json').read_text());observed=asr['chunks']
    words=[w for s in plan['scenes'] for w in s['narration'].split()]
    norm=lambda w:re.sub(r'[^a-z0-9]','',w.lower())
    match=difflib.SequenceMatcher(a=list(map(norm,words)),b=[norm(x['text']) for x in observed],autojunk=False)
    timing={}
    for block in match.get_matching_blocks():
        for j in range(block.size):timing[block.a+j]=observed[block.b+j]['timestamp']
    coverage=len(timing)/len(words)
    if coverage<.80:raise RuntimeError(f'Local word alignment matched only {coverage:.0%}; review narration before export.')
    duration=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(project/'public/narration.mp3')],env=ENV))
    validate_duration(duration,json.loads((project/'brief.json').read_text()))
    starts=[];ends=[]
    for i in range(len(words)):
        ts=timing.get(i)
        if ts:st,en=ts[0] or 0,ts[1] or duration
        else:
            before=max((k for k in timing if k<i),default=None);after=min((k for k in timing if k>i),default=None)
            left=(timing[before][1] or 0) if before is not None else 0
            right=(timing[after][0] or duration) if after is not None else duration
            gap=max(.04,right-left);st=left+gap*(i-(before if before is not None else -1)-1)/max(1,(after if after is not None else len(words))-(before if before is not None else -1)-1);en=min(right,st+.25)
        starts.append(max(0,round(st*30)));ends.append(max(starts[-1]+1,round(en*30)))
    scenes=[];captions=[];cursor=0
    for i,s in enumerate(plan['scenes']):
        n=len(s['narration'].split());start=0 if i==0 else starts[cursor];scenes.append({'start':start,'frames':0})
        for j in range(0,n,5):
            chunk=[{'text':words[k],'start':starts[k],'end':ends[k]} for k in range(cursor+j,min(cursor+j+5,cursor+n))]
            captions.append({'start':chunk[0]['start'],'end':chunk[-1]['end']+2,'words':chunk})
        cursor+=n
    total=round((duration+.4)*30)
    for i,s in enumerate(scenes):s['frames']=(scenes[i+1]['start'] if i+1<len(scenes) else total)-s['start']
    if any(s['frames']>12*30 for s in scenes):raise RuntimeError('A visual beat exceeds 12 seconds; split it before export.')
    save(project/'alignment.json',{'coverage':coverage,'duration':duration,'recognized':asr['text']})
    return {'fps':30,'totalFrames':total,'scenes':scenes,'captions':captions}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('project',type=Path);p.add_argument('--stage',choices=['draft','review','prepare','pilot','finish'],default='draft');a=p.parse_args();project=a.project.resolve()
    project.mkdir(parents=True,exist_ok=True);start=time.monotonic();metrics=json.loads((project/'timings.json').read_text()) if (project/'timings.json').exists() else {}
    lock=(project/'.worker.lock').open('a')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise SystemExit('A worker already owns this project. Read status.json rather than starting a duplicate job.')
    def phase(name,fn):
        save(project/'status.json',{'phase':name,'state':'running','stage':a.stage});t=time.monotonic()
        try:
            v=fn();elapsed=round(time.monotonic()-t,2);metrics[name]=elapsed;save(project/'timings.json',metrics)
            with (project/'time-events.jsonl').open('a') as f:f.write(json.dumps({'phase':name,'stage':a.stage,'seconds':elapsed,'success':True})+'\n')
            return v
        except Exception:
            with (project/'time-events.jsonl').open('a') as f:f.write(json.dumps({'phase':name,'stage':a.stage,'seconds':round(time.monotonic()-t,2),'success':False})+'\n')
            raise
    try:
        if a.stage=='draft':
            phase('local_script',lambda:draft(project));save(project/'status.json',{'phase':'script_ready','state':'local_review_pending','plan':str(project/'plan.json')});print(json.dumps(json.loads((project/'status.json').read_text())));return
        if a.stage=='review':
            verdict=phase('local_review',lambda:review(project))
            save(project/'status.json',{'phase':'script_reviewed','state':'ready' if verdict['approved'] else 'needs_local_repair','issues':verdict['issues']});print(json.dumps(json.loads((project/'status.json').read_text())));return
        if a.stage=='prepare':
            if not (project/'plan.json').exists():raise RuntimeError('Run --stage draft, review the small plan, then use --stage prepare. No voice credits were spent.')
            requested=json.loads((project/'brief.json').read_text()).get('renderer_recipe')
            registered={json.loads(p.read_text()).get('renderer_recipe') for p in (ROOT/'reel-tools/fast/recipes').glob('*.json')}
            if not requested or requested not in registered:
                raise RuntimeError('NEEDS_LOCAL_RECIPE: no matching validated renderer. Route a small task to local_component.py; no OpenAI graphics fallback or voice spending.')
            verdict=phase('local_review',lambda:review(project))
            if not verdict['approved']:raise RuntimeError('Local review requires repair: '+'; '.join(map(str,verdict['issues'])))
            plan=json.loads((project/'plan.json').read_text())
            (project/'public').mkdir(exist_ok=True);(project/'src').mkdir(exist_ok=True)
            if not (project/'node_modules').exists():(project/'node_modules').symlink_to(ROOT/'local-reel-studio/node_modules',target_is_directory=True)
            if not (project/'src/index.tsx').exists():shutil.copyfile(ROOT/'reel-tools/fast/renderer.tsx',project/'src/index.tsx')
            for src,dst in [(ROOT/'reels/2026-11-21_next_meta-ml-templates/local-animation-v2/public/BarlowCondensed-ExtraBold.ttf','display.ttf'),(ROOT/'local-reel-studio/public/NotoSans-Bold.ttf','body.ttf')]:shutil.copyfile(src,project/'public'/dst)
            for license_name in ['BarlowCondensed-OFL.txt','NotoSans-LICENSE.txt']:
                shutil.copyfile(ROOT/'local-reel-studio/public'/license_name,project/'public'/license_name)
            narration='\n\n'.join(s['narration'] for s in plan['scenes'])+'\n'
            if (project/'narration.txt').exists() and (project/'narration.txt').read_text()!=narration:
                raise RuntimeError('Narration text differs from plan. Preserve it and synchronize the revision before generating voice.')
            (project/'narration.txt').write_text(narration)
            fingerprint=hashlib.sha256(narration.encode()).hexdigest();meta=project/'public/narration.voice.json';audio=project/'public/narration.mp3'
            if audio.exists():
                if not meta.exists() or json.loads(meta.read_text()).get('script_sha256')!=fingerprint:raise RuntimeError('Existing voice does not match script; preserve it and choose a new revision folder.')
            else:
                phase('deepak_voice',lambda:run(project,'voice',['python3',ROOT/'reel-tools/elevenlabs.py','--text-file',project/'narration.txt','--output',audio]))
                m=json.loads(meta.read_text());m['script_sha256']=fingerprint;save(meta,m)
            if not (project/'asr.json').exists():
                run(project,'wav',['ffmpeg','-y','-v','error','-i',audio,'-ar','16000','-ac','1',project/'public/narration.wav'])
                phase('local_captions',lambda:run(project,'asr',[NODE,ROOT/'local-reel-studio/engine/media.mjs','transcribe',project]))
            timeline=phase('align',lambda:align(project,plan));save(project/'src/story.json',{'plan':plan,'timeline':timeline})
            save(project/'storyboard.json',{'scenes':[{'heading':s['heading'],'motion':s['motion'],'start_seconds':t['start']/30,'duration_seconds':t['frames']/30} for s,t in zip(plan['scenes'],timeline['scenes'])]})
        if a.stage in ['prepare','pilot']:
            phase('pilot',lambda:run(project,'pilot',[NODE,ROOT/'reel-tools/fast/render.mjs','pilot',project]))
            phase('cover',lambda:run(project,'cover',[NODE,ROOT/'reel-tools/fast/render.mjs','cover',project]))
            save(project/'status.json',{'phase':'pilot_ready','state':'review','preview':str(project/'pilot.mp4')})
        else:
            phase('master',lambda:run(project,'master',[NODE,ROOT/'reel-tools/fast/render.mjs','master',project]))
            phase('decode_and_specs',lambda:run(project,'qa',['python3',ROOT/'reel-tools/reel.py','check',project]))
            from PIL import Image
            with Image.open(project/'thumbnail.png') as im:im.convert('RGB').save(project/'thumbnail.jpg',quality=95,subsampling=0)
            package(project,metrics)
            sys.path.insert(0,str(ROOT/'reel-tools/publishing'))
            from common import after_generation
            after_generation(project)
            save(project/'status.json',{'phase':'complete','state':'ready_for_review','master':str(project/'video_master.mp4')})
        metrics['last_stage_seconds']=round(time.monotonic()-start,2);save(project/'timings.json',metrics)
        print(json.dumps(json.loads((project/'status.json').read_text())))
    except Exception as e:
        save(project/'status.json',{'phase':'blocked','state':'needs_local_recipe' if 'NEEDS_LOCAL_RECIPE:' in str(e) else 'error','message':str(e),'stage':a.stage});raise

if __name__=='__main__':main()
