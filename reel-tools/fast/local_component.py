#!/usr/bin/python3
"""Ask local Qwen for one small candidate component, never a whole reel."""
import argparse,json,time,urllib.request
from pathlib import Path

p=argparse.ArgumentParser(description=__doc__);p.add_argument('--task-file',required=True,type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args()
if a.output.exists():raise SystemExit('Choose a new candidate path; existing artwork is preserved.')
task=a.task_file.read_text()
if len(task)>6000:raise SystemExit('Split the component task into a smaller brief.')
system=('Write one React/Remotion component as TSX, no markdown or explanation. Maximum 70 lines. '
    'Import React and real APIs from remotion only: AbsoluteFill, useCurrentFrame, useVideoConfig, '
    'interpolate, spring, staticFile, Img. Export default function LocalScene(). Use frame-based '
    'SVG/React artwork; no timers, CSS animations, network, node APIs, credentials or external assets. '
    'Canvas 1080x1920. Essential content x180..900 and y420..1440. Large legible exact text. '
    'Implement only this small visual task, not an entire multiscene reel.')
payload={'model':'qwen3.5:9b','stream':False,'think':False,'keep_alive':0,
    'messages':[{'role':'system','content':system},{'role':'user','content':task}],
    'options':{'num_ctx':4096,'num_predict':1400,'temperature':0.2}}
start=time.monotonic();req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
with urllib.request.urlopen(req,timeout=480) as response:result=json.load(response)
if result.get('done_reason')=='length':raise SystemExit('Component hit its cap. Split the task; no automatic retry or OpenAI fallback.')
source=result['message']['content'].strip()
if source.startswith('```'):source='\n'.join(source.splitlines()[1:-1])
if len(source.splitlines())>90 or 'export default' not in source:raise SystemExit('Candidate exceeds the component contract; split the task.')
a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(source+'\n')
a.output.with_suffix('.provenance.json').write_text(json.dumps({'model':'qwen3.5:9b','local':True,'seconds':round(time.monotonic()-start,2),'status':'candidate_needs_compile_and_pilot','openai_fallback':False},indent=2)+'\n')
print(json.dumps({'candidate':str(a.output),'status':'needs_compile_and_pilot'}))
