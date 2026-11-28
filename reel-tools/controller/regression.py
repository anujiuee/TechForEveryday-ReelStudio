"""Read-only regression of historical real-media evidence, never new release QA."""
import hashlib,json,re
from pathlib import Path
from quality import WEIGHTS,normalized

def reply(project,name):
 data=json.loads((project/'worker-results'/name).read_text());content=data['choices'][0]['message']['content'].strip()
 if content.startswith('```'):content=content.split('\n',1)[1].rsplit('```',1)[0]
 return json.loads(content)

def verify(project,overrides=None):
 p=Path(project);overrides=overrides or {}
 def read(n):return overrides.get(n,(p/n).read_bytes())
 def sha(n):return hashlib.sha256(read(n)).hexdigest()
 export=json.loads((p/'evidence/export-check.json').read_text())
 if sha('video_master.mp4')!=export['final_sha256']:raise ValueError('Master changed')
 script=json.loads((p/'exact-script-review.json').read_text())
 if sha('narration.txt')!=script['script_sha256']:raise ValueError('Script changed')
 if json.loads((p/'evidence/cover-jpeg-hash.json').read_text())['jpeg']!=sha('thumbnail.jpg'):raise ValueError('Cover changed')
 av_input=json.loads((p/'evidence/final-av-review-r2-input.json').read_text())
 if av_input['sha256']!=sha('video_master.mp4'):raise ValueError('AV input is stale')
 av=reply(p,'final-av-review-r2.json')
 if av['media_received']!='video and audio' or normalized(av['complete_audio_transcript'])!=normalized(read('narration.txt').decode()):raise ValueError('FullAV/transcript mismatch')
 rubric=reply(p,'final-rubric-audit.json');scores=rubric['category_scores']
 if rubric['weights_percent']!=WEIGHTS or set(scores)!=set(WEIGHTS) or min(scores.values())<8.5:raise ValueError('Rubric category/weight mismatch')
 score=sum(scores[k]*v/100 for k,v in WEIGHTS.items())
 if round(score,1)<=9:raise ValueError('Final weighted score does not pass')
 visual=reply(p,'final-visual-review-r2.json');cover=reply(p,'cover-final-review.json')
 if visual['verdict']!='PASS' or cover['verdict']!='PASS' or min(visual['category_scores'].values())<8.5 or min(v for k,v in cover.items() if isinstance(v,(int,float)) and k!='overall')<8.5:raise ValueError('Final visual/cover review failed')
 frames=json.loads((p/'evidence/final-visual-review-r2-input.json').read_text())
 if frames['master_sha256']!=sha('video_master.mp4'):raise ValueError('Decoded frame review is stale')
 for image in frames['images']:
  if sha(image['path'])!=image['sha256']:raise ValueError('Reviewed decoded image changed')
 srt=' '.join(x for x in read('subtitles.srt').decode().splitlines() if x.strip() and not x.strip().isdigit() and '-->' not in x)
 if normalized(srt)!=normalized(read('narration.txt').decode()):raise ValueError('Canonical captions mismatch')
 return {'status':'historical_evidence_revalidated','weighted_score':round(score,1),'unrounded':score,'master_sha256':sha('video_master.mp4'),'canonical_words':len(read('narration.txt').decode().split()),'scope':'Read-only historical regression. Not a new AI media review or publication approval.'}

if __name__=='__main__':
 import sys
 project=Path(sys.argv[1]);result=verify(project);rejected=[]
 for name in ['narration.txt','video_master.mp4','thumbnail.jpg','subtitles.srt']:
  try:verify(project,{name:(project/name).read_bytes()+b'CHANGED'})
  except ValueError:rejected.append(name)
  else:raise AssertionError('Mutation was accepted: '+name)
 result['changed_assets_rejected']=rejected;print(json.dumps(result))
