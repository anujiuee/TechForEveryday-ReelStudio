"""Official API readbacks/cover completion; credentials remain in existing helpers."""
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'reel-tools/publishing'))
from common import database, config, enqueue, sha
from auth import google_token, instagram_token
import requests

def execute(project,action):
 p=Path(project).resolve()
 if action=='enqueue':return enqueue(p)
 cfg=config();out={}
 with database() as db:rows=db.execute('SELECT platform,state,detail FROM uploads WHERE project=?',(str(p),)).fetchall()
 for row in rows:
  detail=json.loads(row['detail']);platform=row['platform'];report={'state':row['state']}
  if platform=='youtube' and detail.get('video_id'):
   token=google_token();headers={'Authorization':'Bearer '+token};base='https://www.googleapis.com/youtube/v3';vid=detail['video_id']
   r=requests.get(base+'/videos',headers=headers,params={'part':'snippet,status,processingDetails,contentDetails','id':vid},timeout=30);r.raise_for_status();items=r.json().get('items',[])
   if len(items)!=1:raise ValueError('YouTube video is unavailable; preserve and reconcile the existing upload')
   v=items[0]
   if v['snippet']['channelId']!=cfg['youtube']['channel_id']:raise ValueError('Wrong YouTube channel')
   status=v.get('processingDetails',{}).get('processingStatus');report.update(processing=status,visibility=v['status']['privacyStatus'],url='https://www.youtube.com/watch?v='+vid)
   title,_,description=(p/'youtube_title_description.txt').read_text().strip().partition('\n')
   if v['snippet']['title']!=title or v['snippet']['description']!=description.strip():raise ValueError('YouTube copy readback mismatch')
   receipt=p/'evidence/controller-tools/youtube-cover-acceptance.json'
   if status=='succeeded' and not receipt.exists():
    cover=(p/'thumbnail.jpg').read_bytes();r=requests.post('https://www.googleapis.com/upload/youtube/v3/thumbnails/set',params={'videoId':vid,'uploadType':'media'},headers={**headers,'Content-Type':'image/jpeg'},data=cover,timeout=60);r.raise_for_status()
    receipt.parent.mkdir(parents=True,exist_ok=True);receipt.write_text(json.dumps({'at':time.time(),'video_id':vid,'cover_sha256':sha(p/'thumbnail.jpg'),'processing_status_before_submission':status,'accepted':True,'response':r.json(),'actual_player_grid':'unassessed'},indent=2))
   acceptance=json.loads(receipt.read_text()) if receipt.exists() else {}
   report['reviewed_cover_accepted']=acceptance.get('accepted') is True and acceptance.get('video_id')==vid and acceptance.get('cover_sha256')==sha(p/'thumbnail.jpg');report['copy_matches']=True
  elif platform=='instagram' and detail.get('media_id'):
   ig=cfg['instagram'];host='graph.facebook.com' if ig.get('login_mode')=='unified' else 'graph.instagram.com'
   r=requests.get('https://'+host+'/'+ig['graph_version']+'/'+detail['media_id'],headers={'Authorization':'Bearer '+instagram_token()},params={'fields':'id,permalink,caption,media_type,media_product_type'},timeout=30);r.raise_for_status();v=r.json()
   if v.get('caption')!=(p/'instagram_caption.txt').read_text().strip():raise ValueError('Instagram copy readback mismatch')
   report.update(url=v['permalink'],copy_matches=True)
  for name in ['message','video_id','media_id','container_id']:
   if name in detail:report[name]=detail[name]
  out[platform]=report
 return out

if __name__=='__main__':
 try:print(json.dumps(execute(sys.argv[1],sys.argv[2])))
 except Exception as exc:print(json.dumps({'error':type(exc).__name__}));raise SystemExit(1)
