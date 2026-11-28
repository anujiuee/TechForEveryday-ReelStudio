"""Actual source acquisition, independent of whether a planner remembers to fetch."""
import concurrent.futures,json,time,urllib.parse
from discovery import timestamp
from store import atomic
# Starting points, not claims of freshness or editorial recommendations.
SEEDS=[
 ('models','https://openai.com/news/rss.xml'),
 ('models','https://www.anthropic.com/news'),
 ('models','https://blog.google/technology/ai/rss/'),
 ('models','https://mistral.ai/news'),
 ('apps','https://blog.google/products-and-platforms/products/rss/'),
 ('apps','https://blogs.microsoft.com/feed/'),
 ('apps','https://www.perplexity.ai/hub/blog'),
 ('apps','https://www.producthunt.com/feed'),
 ('open_source','https://huggingface.co/blog/feed.xml'),
 ('open_source','https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=15'),
 ('open_source','https://api.github.com/repos/vllm-project/vllm/releases?per_page=10'),
 ('research','https://research.google/blog/rss/'),
 ('research','https://www.microsoft.com/en-us/research/feed/'),
 ('research','https://bair.berkeley.edu/blog/feed.xml'),
 ('research','https://rss.arxiv.org/rss/cs.AI'),
 ('research','https://deepmind.google/blog/rss.xml'),
]

def scan(ops):
    from retrieval import fetch
    results=[]
    def get(item):
        category,url=item
        try:return category,url,fetch(url),None
        except Exception as exc:return category,url,None,type(exc).__name__
    # Independent read-only requests; source files/state are committed serially.
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for category,url,raw,error in pool.map(get,SEEDS):
            if error:
                rec=ops.j.put({'kind':'retrieval_failure','url':url,'category_hint':category,'error_type':error,'at':time.time()})
                results.append({'url':url,'error_type':error,'receipt':rec['id']});continue
            result=ops.store_source(url,raw,category)
            results.append({'url':url,'category_hint':category,**result})
    lo=timestamp(ops.s['window']['start']);hi=timestamp(ops.s['window']['end'])
    fresh=[dict(e,retrieval_id=r['receipt']) for r in results for e in [e for e in r.get('events',[]) if lo<=timestamp(e['timestamp'])<=hi][:8]]
    summary={'attempted':len(results),'successful':sum('error_type' not in r for r in results),'sources':[{k:r.get(k) for k in ['url','category_hint','receipt','error_type']} for r in results],'events_in_window':fresh[:60],'scope':'Actual starting-point retrievals. Category hints and event publication dates need independent primary verification; not a discovery approval.'}
    atomic(ops.path('evidence/source-scan.json'),summary);ops.s['source_scan']=summary;ops.save()
    return summary

def search(ops,query):
    from browser import Browser
    if not isinstance(query,str) or not 3<=len(query)<=300:raise ValueError('Search query needs 3..300 characters')
    b=Browser(ops.p,ops.s['id'])
    try:
        tab=b.open('search','https://www.google.com/search?'+urllib.parse.urlencode({'q':query}),['https://www.google.com'])
        data=b.execute(tab,"return {url:page.url(),text:(await page.locator('body').innerText()).slice(0,18000),links:await page.locator('a').evaluateAll(as=>as.map(a=>({title:a.innerText,url:a.href})).filter(a=>a.title&&a.url.startsWith('https://')&&!new URL(a.url).hostname.endsWith('google.com')).slice(0,40))};")
    finally:b.close()
    if not isinstance(data,dict) or not data.get('text'):raise RuntimeError('SEARCH_BLOCKED: no browser result')
    name='evidence/search-'+str(time.time_ns())+'.json';atomic(ops.path(name),data)
    rec=ops.j.put({'kind':'search','query':query,'file':name,'at':time.time()});ops.s.setdefault('searches',[]).append(rec['id']);ops.save()
    return {'receipt':rec['id'],**data,'scope':'Search results only; fetch original sources and verify original timestamps before eligibility.'}
