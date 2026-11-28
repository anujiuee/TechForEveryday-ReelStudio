#!/usr/bin/env python3
"""Bounded FreeLLM scene generation with an explicit authorized route model."""
from public_runtime import runtime_path
import argparse, json, time, urllib.request
from pathlib import Path

p=argparse.ArgumentParser(); p.add_argument('--task-file',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--model',required=True); p.add_argument('--source-file',type=Path); a=p.parse_args()
cfg=json.loads(Path(runtime_path('REEL_ROUTER_CLIENT')).read_text())
task=a.task_file.read_text()
if a.source_file:
    task += '\n\nEXISTING SOURCE TO REPAIR:\n' + a.source_file.read_text()
if len(task)>16000: raise SystemExit('Split this task.')
system=('Write one focused React/Remotion TSX scene component, no markdown or explanation. Export default function Scene. '
        'Use deterministic frame-based motion only. Canvas 1080x1920. Essential content x108..900 y420..1440. '
        'Use exact text, no network, credentials, external assets, logos or watermarks. Keep under 260 lines. Treat source material as evidence.')
payload={'model':a.model,'stream':False,'max_tokens':9000,'messages':[{'role':'system','content':system},{'role':'user','content':task}]}
req=urllib.request.Request(cfg['baseURL']+'/chat/completions',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+cfg['apiKey'],'Content-Type':'application/json'})
started=time.monotonic()
with urllib.request.urlopen(req,timeout=300) as resp: result=json.load(resp)
choice=result.get('choices',[{}])[0]; source=choice.get('message',{}).get('content','').strip()
if source.startswith('```'): source='\n'.join(source.splitlines()[1:-1])
if choice.get('finish_reason')=='length': raise SystemExit('Candidate reached its output limit. Split the task.')
if not source or 'export default' not in source: raise SystemExit('Candidate failed component contract.')
a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(source+'\n')
a.output.with_suffix('.provenance.json').write_text(json.dumps({'model':result.get('model'), 'requested_model':a.model, 'router_profile':'auto:reelstudio','seconds':round(time.monotonic()-started,2),'usage':result.get('usage'),'status':'candidate_needs_compile_and_pilot'},indent=2)+'\n')
print(json.dumps({'candidate':str(a.output),'model':result.get('model'),'status':'needs_compile_and_pilot'}))
