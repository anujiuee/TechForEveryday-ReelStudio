"""Fixed-endpoint HTTP child. Parent enforces a true wall deadline; no secrets on argv/stdout."""
import json,sys,urllib.request,urllib.error
from pathlib import Path
BASE='http://127.0.0.1:3001/v1'
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args):raise ValueError('Router redirects forbidden')
def main():
 cfg=json.loads(Path(sys.argv[1]).read_text())
 if cfg.get('baseURL')!=BASE:raise ValueError('Unauthorized router endpoint')
 body=sys.stdin.buffer.read();request=urllib.request.Request(BASE+'/chat/completions',data=body,headers={'Authorization':'Bearer '+cfg['apiKey'],'Content-Type':'application/json'})
 try:
  with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect).open(request,timeout=float(sys.argv[2])) as response:result=json.load(response)
  print(json.dumps({'result':result}),flush=True)
 except urllib.error.HTTPError as exc:
  data=exc.read(65536).decode(errors='replace').lower();category='unknown'
  for label,terms in [('context_budget',['context_length','too large','request too large','tokens per minute']),('daily_quota',['per day','daily','rpd','tpd']),('account_auth',['signup','sign up','invalid api key','unauthorized','authentication failed']),('media_schema',['unsupported','mime','image_url','invalid argument']),('upstream_capacity',['overload','capacity','high demand'])]:
   if any(term in data for term in terms):category=label;break
  try:delay=max(1,min(86400,float(exc.headers.get('Retry-After','60'))))
  except (ValueError,TypeError):delay=60
  code=exc.code;exc.close();print(json.dumps({'http_error':{'status':code,'category':category,'retry_after_seconds':delay}}),flush=True)
 except Exception as exc:print(json.dumps({'failure_type':type(exc).__name__}),flush=True)
if __name__=='__main__':
 try:main()
 except Exception as exc:print(json.dumps({'failure_type':type(exc).__name__}),flush=True)
