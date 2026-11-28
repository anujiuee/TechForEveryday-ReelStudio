"""Distinct free-provider pins from the authorized inventory, never arbitrary catalog models."""
from public_runtime import runtime_path
import json,re,sqlite3
from contextlib import closing
from pathlib import Path
CATALOG=Path(runtime_path('REEL_ROUTER_CATALOG'))
EXCLUDE=re.compile(r'prompt.guard|safeguard|qwen3guard|diffusion|micro|(?:^|/)(?:allam|liquid/lfm)|(?:^|[-/])(?:0\.[0-9]+b|1b|1\.7b|3b)(?:[-:/]|$)',re.I)
PREFERRED=['cloudflare:@cf/mistralai/mistral-small-3.1-24b-instruct','ovh:DeepSeek-V4.1-Flash-1017','cloudflare:@cf/aisingapore/gemma-sea-lion-v4-27b-it','openrouter:baidu/ernie-5.5-flash-preview:free','cloudflare:@cf/meta/llama-3.3-70b-instruct-fp8-fast','google:gemini-3-flash-preview','ovh:Qwen2.5-VL-72B-Instruct','google:gemini-3.6-flash','groq:openai/gpt-oss-120b','groq:qwen/qwen3.8-27b','google:gemini-3.5-flash-lite','ovh:Mistral-Small-3.2-24B-Instruct-2506','cloudflare:@cf/openai/gpt-oss-120b']

def metadata(path=CATALOG):
    if not path.is_file():return {}
    with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=5)) as db:
        return {(p,m):{'enabled':bool(e),'vision':bool(v),'context':c,'tpm':t} for p,m,e,v,c,t in db.execute('SELECT platform,model_id,enabled,supports_vision,context_window,tpm_limit FROM models')}

def candidates(family,inventory_path,catalog_path=CATALOG):
    inv=json.loads(Path(inventory_path).read_text());meta=metadata(catalog_path);result=[]
    for r in inv['routes']:
        platform,name=r['platform'],r['model'];info=meta.get((platform,name),{})
        if info.get('enabled') is False or platform=='aihorde' or EXCLUDE.search(name):continue
        if family=='review' and 'nemotron-3.5-bolt-e4b' in name:continue  # Live full-checklist probe was incomplete; keep for compact tasks.
        if family=='av' and not (platform=='google' and name.startswith('gemini-')):continue
        if family=='vision' and not (info.get('vision') or platform=='google' and name.startswith(('gemini-','gemma-'))):continue
        pin=platform+':'+name
        if pin not in result:result.append(pin)
    def rank(pin):
        priority=PREFERRED.index(pin) if pin in PREFERRED else 30
        if family in ['planner','code'] and pin=='groq:openai/gpt-oss-120b':priority=-3
        if family in ['planner','code'] and pin=='groq:qwen/qwen3.8-27b':priority=-2
        if family=='review' and pin=='llm7:gpt-oss:20b':priority=-4
        if family=='review' and pin=='llm7:mistral-Nemo-Instruct-2407':priority=-3
        if family=='review' and pin=='google:gemini-3.7-flash':priority=-2
        if family=='review' and pin=='google:gemini-3.1-flash-lite':priority=-1
        if family=='code' and any(x in pin.lower() for x in ['coder','laguna','kimi','glm-5']):priority=12
        if 'reflection' in pin or 'reasoning' in pin:priority+=30
        return priority,pin
    result.sort(key=rank)
    # Interleave providers after the preferred verified candidates to reach separate pools.
    return result

def pinned_route(selected):
    if ':' not in selected or selected.startswith('auto:'):return None
    return tuple(selected.split(':',1))
