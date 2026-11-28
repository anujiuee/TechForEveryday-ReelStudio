from pathlib import Path
import json,re,difflib,hashlib,sys,subprocess
p=Path(sys.argv[1]);text=(p/'narration.txt').read_text().strip();asr=json.loads((p/'evidence/asr.json').read_text())
norm=lambda s:re.sub('[^a-z0-9]','',s.lower())
canonical=text.split();a='';refs=[]
for i,w in enumerate(canonical):
 for c in norm(w):a+=c;refs.append(i)
b='';times=[]
for w in asr['words']:
 n=norm(w['text'])
 for i,c in enumerate(n):b+=c;times.append((w['start']+(w['end']-w['start'])*i/max(1,len(n)),w['start']+(w['end']-w['start'])*(i+1)/max(1,len(n))))
matches={};matched=0
for block in difflib.SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks():
 for j in range(block.size):matches.setdefault(refs[block.a+j],[]).append(times[block.b+j]);matched+=1
assert matched/len(a)>.98,(matched,len(a))
words=[]
for i,w in enumerate(canonical):
 ts=matches.get(i);assert ts,w
 words.append({'text':w,'start':min(t[0]for t in ts),'end':max(t[1]for t in ts),'matched_chars':len(ts),'characters':len(norm(w))})
captions=[];pending=[]
def emit():
 if pending:
  captions.append({'text':' '.join(w['text']for w in pending),'startMs':round(pending[0]['start']*1000),'endMs':round(pending[-1]['end']*1000)+80,'timestampMs':None,'confidence':None});pending.clear()
for w in words:
 if pending and (len(pending)>=4 or len(' '.join(x['text']for x in pending))+len(w['text'])+1>30):emit()
 pending.append(w)
 if re.search('[.?!]"?$',w['text']):emit()
emit()
for i,c in enumerate(captions[:-1]):c['endMs']=min(c['endMs'],captions[i+1]['startMs'])
def stamp(ms):
 h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000);return f'{h:02}:{m:02}:{s:02},{ms:03}'
(p/'subtitles.srt').write_text('\n\n'.join(f'{i+1}\n{stamp(c["startMs"])} --> {stamp(c["endMs"])}\n{c["text"]}'for i,c in enumerate(captions))+'\n')
(p/'src/captions.json').write_text(json.dumps(captions,indent=2))

# Scene narration must concatenate to the canonical script; never invent or rewrite it.
plan=json.loads((p/'storyboard.json').read_text());scenes=plan['scenes']
if [norm(w) for s in scenes for w in s['narration'].split()]!=[norm(w) for w in canonical]:raise ValueError('Scene narration differs from canonical word sequence')
cursor=0;starts=[]
for scene in scenes:
 starts.append(round(words[cursor]['start']*30));cursor+=len(scene['narration'].split())
starts[0]=0
duration=json.loads((p/'project.json').read_text())['durationInFrames'];timeline=[{'id':scenes[i].get('id',str(i+1)),'from':st,'duration':(starts[i+1] if i+1<len(starts) else duration)-st} for i,st in enumerate(starts)]
(p/'src/timeline.json').write_text(json.dumps(timeline,indent=2))
receipt={'script_sha256':hashlib.sha256((p/'narration.txt').read_bytes()).hexdigest(),'canonical_words':len(words),'character_coverage':matched/len(a),'cues':len(captions),'word_timings':words,'captions':captions,'timeline':timeline,'method':'Canonical words; local ASR supplies timing only'}
(p/'evidence/canonical-alignment.json').write_text(json.dumps(receipt,indent=2));print(json.dumps({'coverage':receipt['character_coverage'],'cues':len(captions)}))
