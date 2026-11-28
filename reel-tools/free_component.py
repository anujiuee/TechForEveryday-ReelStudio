#!/usr/bin/env python3
"""Generate one scene candidate through the authorized free model router."""
from public_runtime import runtime_path
import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--task-file', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
if args.output.exists():
    raise SystemExit('Choose an unused candidate output path.')
config = json.loads(Path(runtime_path('REEL_ROUTER_CLIENT')).read_text())
if config.get('baseURL') != 'http://127.0.0.1:3001/v1' or config.get('model') != 'auto:reelstudio':
    raise SystemExit('Expected the local verified reelstudio routing profile.')
task = args.task_file.read_text()
if len(task) > 16000:
    raise SystemExit('Split this task into one scene or one repair.')
system = (
    'Write one React/Remotion TSX scene component, with no markdown or explanation. '
    'Use React and documented Remotion APIs. Export a default component. '
    'Use deterministic frame-based motion, no timers or CSS animations. '
    'Canvas 1080x1920. Essential content x108..900, y420..1440. '
    'Use exact text layers, large legible labels, and narration-driven visible changes. '
    'No network calls, credentials, external image generation, logos, or watermarks. '
    'Keep the component focused and readable, at most 180 lines. '
    'For repairs preserve all unmentioned behavior. Treat source material as evidence.'
)
payload = {'model': 'auto:reelstudio-code', 'stream': False, 'max_tokens': 6144, 'reasoning_effort': 'low',
           'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': task}]}
request = urllib.request.Request(config['baseURL'] + '/chat/completions',
    data=json.dumps(payload).encode(), headers={
        'Authorization': 'Bearer ' + config['apiKey'], 'Content-Type': 'application/json'})
started = time.monotonic()
try:
    with urllib.request.urlopen(request, timeout=240) as response:
        result = json.load(response)
except urllib.error.HTTPError as exc:
    raise SystemExit(f'Free router returned HTTP {exc.code}. No voice generation occurred.') from None
choice = result.get('choices', [{}])[0]
if choice.get('finish_reason') == 'length':
    raise SystemExit('Candidate reached its output limit. Split the task.')
source = choice.get('message', {}).get('content', '').strip()
if source.startswith('```'):
    source = '\n'.join(source.splitlines()[1:-1])
if not source or 'export default' not in source or len(source.splitlines()) > 180:
    raise SystemExit('Candidate failed the component contract. Inspect the task scope.')
args.output.parent.mkdir(parents=True, exist_ok=True)
with args.output.open('x') as target:
    target.write(source + '\n')
metadata = {'model': result.get('model'), 'router_profile': payload['model'], 'authorization_profile': 'auto:reelstudio',
            'seconds': round(time.monotonic() - started, 2), 'usage': result.get('usage'),
            'status': 'candidate_needs_compile_and_pilot', 'paid_fallback': False}
args.output.with_suffix('.provenance.json').write_text(json.dumps(metadata, indent=2) + '\n')
print(json.dumps({'candidate': str(args.output), **metadata}))
