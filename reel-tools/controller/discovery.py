"""Original timestamp extraction and fail-closed discovery provenance checks."""
import datetime,email.utils,html,json,re,urllib.parse,xml.etree.ElementTree as ET
from pathlib import Path
from store import digest
from transport import parsed_reply
from production_policy import policy

def timestamp(value):
 if not isinstance(value,str):raise ValueError('Timestamp missing')
 if re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError('Date-only freshness is not sufficient')
 try:d=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
 except ValueError:d=email.utils.parsedate_to_datetime(value)
 if not d.tzinfo:raise ValueError('Timestamp timezone missing')
 return d.timestamp()

def readable(raw):
 text=raw.decode(errors='replace')
 main=re.search(r'<main\b[^>]*>(.*?)</main\s*>',text,re.S|re.I)
 if main:text=main.group(1)
 text=re.sub(r'<(script|style)\b[^>]*>.*?</\1>',' ',text,flags=re.S|re.I)
 return re.sub(r'\s+',' ',html.unescape(re.sub('<[^>]+>',' ',text))).strip()

def events(raw,url):
 text=raw.decode(errors='replace');out=[]
 def add(link,date,kind,title=None):
  try:t=timestamp(date)
  except (ValueError,TypeError,OverflowError):return
  if isinstance(link,str) and link.startswith('https://'):out.append({'url':link,'timestamp':datetime.datetime.fromtimestamp(t,datetime.timezone.utc).isoformat(),'kind':kind,'title':title})
 try:
  root=ET.fromstring(raw)
  for node in root.iter():
   if node.tag.split('}')[-1] not in ['item','entry']:continue
   links=[];date=None
   for e in node:
    tag=e.tag.split('}')[-1]
    if tag=='link':links.append(e.get('href') or e.text)
    if tag in ['pubDate','published']:date=e.text
   title=next((e.text for e in node if e.tag.split('}')[-1]=='title'),None)
   for link in links:add(link,date,'original_feed_publication',title)
 except ET.ParseError:pass
 def walk(value,root=False):
  if isinstance(value,list):
   for v in value:walk(v,False)
  elif isinstance(value,dict):
   if value.get('datePublished'):
    # A related/nested article without its own URL cannot date this page.
    link=value.get('url') or value.get('mainEntityOfPage') or (url if root and value.get('@type') in ['NewsArticle','Article','BlogPosting','TechArticle'] else None)
    if isinstance(link,dict):link=link.get('@id')
    add(link,value['datePublished'],'datePublished')
   for field in ['published_at','merged_at']:
    if value.get(field) and value.get('html_url'):add(value['html_url'],value[field],field,value.get('name') or value.get('title'))
   for v in value.values():
    if isinstance(v,(dict,list)):walk(v)
 try:walk(json.loads(text),True)
 except ValueError:pass
 for script in re.findall(r'<script[^>]*type=[\"\']application/ld\+json[\"\'][^>]*>(.*?)</script>',text,re.S|re.I):
  try:walk(json.loads(script),True)
  except ValueError:pass
 for date in re.findall(r'<meta[^>]*(?:property|name)=[\"\']article:published_time[\"\'][^>]*content=[\"\']([^\"\']+)',text,re.I):add(url,date,'article:published_time')
 unique={(x['url'],x['timestamp'],x['kind']):x for x in out};return list(unique.values())

def validate(project,journal,state,decision='PROCEED'):
 p=Path(project);identifier=state.get('reviews',{}).get('discovery_review','');rec=journal.get(identifier)
 if rec.get('kind')!='model' or rec.get('role')!='discovery_review':raise ValueError('Independent discovery receipt missing')
 for n in ['discovery.json','sources.md','brief.json']:
  if rec.get('artifact_hashes',{}).get(n)!=digest(p/n):raise ValueError('Discovery review is stale')
 reply=parsed_reply(rec)
 if reply.get('verdict')!='PASS' or reply.get('decision')!=decision or reply.get('required_repairs'):raise ValueError('Independent discovery decision did not pass')
 author_id=state.get('authors',{}).get('discovery.json')
 if not author_id:raise ValueError('Actual discovery author is missing')
 author=journal.get(author_id)
 if author.get('artifact_hashes',{}).get('discovery.json')!=digest(p/'discovery.json'):raise ValueError('Discovery changed after recorded authorship')
 if all(author.get('actual_route',{}).get(k)==rec.get('actual_route',{}).get(k) for k in ['platform','model']):raise ValueError('Discovery author cannot independently select/approve their own comparison')
 d=json.loads((p/'discovery.json').read_text());window=state['window'];lo=timestamp(window['start']);hi=timestamp(window['end'])
 if any(timestamp(d.get('window',{}).get(k))!=timestamp(window[k]) for k in ['start','end']):raise ValueError('Discovery widened or changed the actual24h window')
 rules=policy()['discovery']
 coverage=d.get('source_coverage',[]);categories=set();domains=set();retrievals=[];seen=set()
 for item in coverage:
  r=journal.get(item['retrieval_id'])
  if r.get('kind')!='retrieval' or item.get('url') not in [r.get('url'),*(r.get('redirect_chain') or [])]:raise ValueError('Invented discovery/source coverage')
  canonical_url=(r.get('redirect_chain') or [r['url']])[-1].rstrip('/')
  if canonical_url in seen:raise ValueError('Duplicate source cannot inflate discovery coverage')
  seen.add(canonical_url)
  if digest(p/r['file'])!=r['sha256']:raise ValueError('Retrieved source changed')
  if item.get('category') not in ['models','apps','open_source','research'] or reply.get('source_categories',{}).get(r['id'])!=item.get('category'):raise ValueError('Discovery category mismatch for receipt '+r['id']+' URL '+r['url']+': artifact='+str(item.get('category'))+', independent='+str(reply.get('source_categories',{}).get(r['id']))+'; repair coverage from actual evidence, then obtain a fresh independent review')
  categories.add(item['category']);domains.add(urllib.parse.urlparse(r['url']).hostname);retrievals.append(r)
 if not set(rules['required_categories']).issubset(categories) or len(retrievals)<rules['minimum_sources'] or len(domains)<rules['minimum_domains']:raise ValueError('DISCOVERY_BLOCKED: source coverage incomplete: '+str(len(retrievals))+'/'+str(rules['minimum_sources'])+' successful unique sources; '+str(len(domains))+'/'+str(rules['minimum_domains'])+' domains; missing categories '+str(sorted(set(rules['required_categories'])-categories))+'. Add actual retrieved receipt-backed coverage and obtain a fresh independent review.')
 qualified=[]
 for candidate in d.get('candidates',[]):
  if not candidate.get('eligible'):continue
  event=timestamp(candidate['announced_at']);url=candidate['primary_url']
  if not lo<=event<=hi:raise ValueError('Candidate outside exact freshness window: '+url+' at '+str(candidate.get('announced_at'))+'; actual window '+str(window))
  if not any(e['url'].rstrip('/')==url.rstrip('/') and abs(timestamp(e['timestamp'])-event)<1 for r in retrievals for e in r.get('events',[])):raise ValueError('Original event timestamp not actually retrieved for '+url+' at '+str(candidate.get('announced_at'))+'; fetch original announcement/feed/release evidence, never infer dateModified freshness')
  if any((x.get('primary_url') or '').rstrip('/')==url.rstrip('/') for x in state.get('prior_topics',[])):raise ValueError('Previously published announcement is not novel')
  qualified.append(candidate)
 if decision=='NO_GO':
  if qualified or len(retrievals)<rules['no_go_minimum_sources'] or len(domains)<rules['no_go_minimum_domains']:raise ValueError('NO_GO requires completed broad discovery with no eligible story')
 else:
  if len(qualified)<rules['candidate_shortlist'] and not d.get('qualified_shortfall_reason'):raise ValueError('Three verified distinct topics or a documented genuine shortfall required')
  if not qualified or len({x['primary_url'] for x in qualified})!=len(qualified):raise ValueError('Missing or duplicate eligible candidates')
  selected=d.get('selected',{}).get('primary_url')
  if selected not in [x['primary_url'] for x in qualified] or selected!=json.loads((p/'brief.json').read_text()).get('primary_url'):raise ValueError('Selected story/brief mismatch')
 return reply

def coverage_preflight(project,journal,state):
 """Cheap measurable prerequisites before spending on independent review."""
 p=Path(project);d=json.loads((p/'discovery.json').read_text());rules=policy()['discovery'];urls=set();domains=set();categories=set()
 for item in d.get('source_coverage',[]):
  r=journal.get(item.get('retrieval_id',''))
  if r.get('kind')!='retrieval' or item.get('url') not in [r.get('url'),*(r.get('redirect_chain') or [])]:raise ValueError('Coverage must reference actual retrieved URLs/receipt IDs')
  if digest(p/r['file'])!=r['sha256']:raise ValueError('Coverage source changed')
  url=(r.get('redirect_chain') or [r['url']])[-1].rstrip('/');urls.add(url);domains.add(urllib.parse.urlparse(url).hostname);categories.add(item.get('category'))
 missing=sorted(set(rules['required_categories'])-categories)
 if len(urls)<rules['minimum_sources'] or len(domains)<rules['minimum_domains'] or missing:
  raise ValueError('Coverage needs '+str(rules['minimum_sources'])+' actual distinct sources and '+str(rules['minimum_domains'])+' domains across '+str(rules['required_categories'])+'; current='+str(len(urls))+' sources/'+str(len(domains))+' domains; missing categories='+str(missing)+'. Source coverage is separate from the three-topic shortlist; use the actual receipt IDs already provided.')
 return {'sources':len(urls),'domains':len(domains),'categories':sorted(categories)}
