"""Read-only browser evidence through the existing authenticated local browse CLI.

Only fixed scripts and scoped job-owned tabs; no arbitrary model JavaScript,
credential-page access, posting, messages, purchases or permission changes.
"""
from public_runtime import runtime_path
import json,re,shutil,subprocess,time,os
from pathlib import Path

BROWSE=runtime_path('REEL_BROWSE')
class Browser:
 def __init__(self,project,job):self.p=Path(project);self.prefix='rc-'+job[:10];self.group=self.prefix;self.owned=[]
 def call(self,tool,args):
  r=subprocess.run([BROWSE,tool,'--json',json.dumps(args)],capture_output=True,text=True,timeout=50)
  if r.returncode:raise RuntimeError('BROWSER_BLOCKED: '+r.stderr[-300:])
  text=r.stdout;start=text.find('{')
  if start<0:raise RuntimeError('Browser returned no structured evidence')
  try:return json.JSONDecoder().raw_decode(text[start:])[0]
  except ValueError:raise RuntimeError('Browser response could not be decoded')
 def open(self,suffix,url,origins):
  name=self.prefix+'-'+suffix
  self.call('tabs',{'action':'new','id':name,'url':url,'group':self.group,'keepOpen':True,'keepVisible':True,'allowedOrigins':origins})
  if name not in self.owned:self.owned.append(name)
  return name
 def execute(self,tab,code):
  if tab not in self.owned:raise ValueError('Not a job-owned browser tab')
  return self.call('execute',{'tab':tab,'code':code,'timeoutMs':45000})
 def close(self):
  if self.owned:
   try:self.call('tabs',{'action':'close','tabs':self.owned})
   except Exception:pass
   self.owned=[]
 def rights(self):
  tab=self.open('rights','https://elevenlabs.io/app/subscription/creative',['https://elevenlabs.io'])
  for _ in range(3):
   data=self.execute(tab,"return {url:page.url(),text:await page.locator('body').innerText()};")
   if not data.get('url','').startswith('https://elevenlabs.io/app/subscription'):raise RuntimeError('Voice account needs authenticated browser access')
   match=re.search(r"currently on ([A-Za-z]+) plan",data.get('text',''),re.I)
   if match:
    data['plan']=match.group(1).title();data['observed_at']=time.time();return data
   time.sleep(1)
  raise RuntimeError('Current voice plan was not visible; no voice credits spent')
 def capture(self,tab,name):
  rel=self.prefix+'/'+name+'.png'
  code="await files.write("+json.dumps(self.prefix+'/ownership.txt')+",'ReelStudio owned proof');let path=files.path("+json.dumps(rel)+");await page.screenshot({path});return {path,url:page.url()};"
  result=self.execute(tab,code);source=Path(result['path']).resolve()
  if not str(source).startswith('/tmp/opencode-browser-files-') or source.suffix!='.png':raise ValueError('Unexpected browser proof path')
  target=self.p/'evidence/controller-browser'/source.name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
  return str(target.relative_to(self.p))
 def player(self,suffix,url,origin):
  tab=self.open(suffix,url,[origin]);self.execute(tab,'return {snapshot:await snapshot(),count:await page.locator("video").count()};')
  # UI pause keeps Instagram's application state in sync, unlike video.pause alone.
  data=self.execute(tab,"let v=page.locator('video').first();let s=await v.evaluate(v=>({paused:v.paused,duration:v.duration}));if(!s.paused){let b=await v.boundingBox();await page.mouse.click(b.x+b.width/2,b.y+b.height/2);}return {state:await v.evaluate(v=>({paused:v.paused,duration:v.duration,width:v.videoWidth,height:v.videoHeight,muted:v.muted}))};")
  duration=data['state']['duration']
  if not isinstance(duration,(int,float)) or not 25<duration<95:raise ValueError('Processed player not ready or wrong asset')
  captures=[]
  for label,second in [('opening',1),('middle',duration/2),('ending',duration-1.5)]:
   code="let s=await page.locator('video').first().evaluate(async v=>{v.muted=true;v.playbackRate=1;await new Promise((resolve,reject)=>{let id=setTimeout(()=>reject(new Error('seek timeout')),6000);v.addEventListener('seeked',()=>{clearTimeout(id);resolve();},{once:true});v.currentTime="+str(round(second,3))+";});await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));return {time:v.currentTime,paused:v.paused,width:v.videoWidth,height:v.videoHeight,duration:v.duration,muted:v.muted};});return {state:s,url:page.url()};"
   state=self.execute(tab,code);captures.append({'label':label,'state':state['state'],'screenshot':self.capture(tab,suffix+'-'+label)})
  # Observe natural normal-speed advancement separately from paused seek proofs.
  self.execute(tab,"let v=page.locator('video').first();await v.evaluate(v=>{v.currentTime="+str(round(duration/2,3))+";});let b=await v.boundingBox();let p=await v.evaluate(v=>v.paused);if(p)await page.mouse.click(b.x+b.width/2,b.y+b.height/2);return {started:await v.evaluate(v=>({time:v.currentTime,paused:v.paused,rate:v.playbackRate}))};")
  start=self.execute(tab,"return {state:await page.locator('video').first().evaluate(v=>({time:v.currentTime,paused:v.paused,rate:v.playbackRate}))};")
  time.sleep(1.3)
  end=self.execute(tab,"return {state:await page.locator('video').first().evaluate(v=>({time:v.currentTime,paused:v.paused,rate:v.playbackRate}))};")
  if end['state']['paused'] or end['state']['rate']!=1 or end['state']['time']<=start['state']['time']:raise RuntimeError('Normal processed playback did not advance')
  captures.append({'label':'normal_playing','state':end['state'],'screenshot':self.capture(tab,suffix+'-normal-playing')})
  return {'url':url,'samples':captures,'advancement':{'start':start['state'],'end':end['state']},'surface':'desktop Chrome','audio':'muted; human listening unassessed'}
 def grids(self,instagram_id,youtube_id):
  handle=os.environ.get('REEL_INSTAGRAM_HANDLE','')
  channel=os.environ.get('REEL_YOUTUBE_CHANNEL_ID','')
  if not re.fullmatch(r'[A-Za-z0-9_.]+',handle) or not re.fullmatch(r'[A-Za-z0-9_-]+',channel):raise ValueError('Configure your own REEL_INSTAGRAM_HANDLE and REEL_YOUTUBE_CHANNEL_ID')
  pages=[('ig-reels','https://www.instagram.com/'+handle+'/reels/','https://www.instagram.com',instagram_id),('ig-posts','https://www.instagram.com/'+handle+'/','https://www.instagram.com',instagram_id),('yt-shorts','https://www.youtube.com/channel/'+channel+'/shorts','https://www.youtube.com',youtube_id)]
  result=[]
  for name,url,origin,identifier in pages:
   if not re.fullmatch(r'[A-Za-z0-9_-]+',identifier):raise ValueError('Invalid published media ID')
   tab=self.open(name,url,[origin]);count=0
   for _ in range(3):
    data=self.execute(tab,'return {snapshot:await snapshot(),links:await page.locator('+json.dumps('a[href*="'+identifier+'"]')+').count(),url:page.url()};');count=data['links']
    if count:break
    time.sleep(1)
   if not count:raise RuntimeError('New public item not visible on '+name+' grid yet')
   result.append({'surface':name,'url':data['url'],'matching_public_link':True,'screenshot':self.capture(tab,name)})
  return result
