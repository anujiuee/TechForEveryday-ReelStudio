"""Compact accounting from actual router receipts, including known failed-call usage."""
def summarize(records):
    models={};unknown_failures=0
    for r in records:
        if r.get('kind') not in ['model','model_failure']:continue
        route=r.get('actual_route') or {};usage=r.get('usage') or {}
        if not route.get('platform') or not route.get('model'):
            if r.get('kind')=='model_failure':unknown_failures+=1
            continue
        key=route['platform']+'/'+route['model']
        bucket=models.setdefault(key,{'successful_calls':0,'failed_calls':0,'input_tokens':0,'output_tokens':0,'total_tokens':0,'reported_cost':0})
        bucket['successful_calls' if r['kind']=='model' else 'failed_calls']+=1
        for target,source in [('input_tokens','prompt_tokens'),('output_tokens','completion_tokens'),('total_tokens','total_tokens')]:bucket[target]+=usage.get(source,0) or 0
        bucket['reported_cost']+=float(usage.get('cost') or 0)
    return {'by_actual_provider_model':models,'known_total_tokens':sum(x['total_tokens'] for x in models.values()),'failed_attempts_without_usage':unknown_failures,'openai_api_calls_in_worker':sum(x['successful_calls']+x['failed_calls'] for k,x in models.items() if k.startswith('openai/')),'codex_setup_and_dispatch_usage':'Separate; not measured by this worker','elevenlabs_credits':'Separate existing account; voice receipt records actual call/reuse'}
