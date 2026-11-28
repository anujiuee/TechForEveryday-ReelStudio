"""Local Whisper timing only; no cloud ASR/model API."""
from public_runtime import runtime_path
from pathlib import Path
import json,subprocess,sys,wave
import numpy as np
from faster_whisper import WhisperModel
p=Path(sys.argv[1]);out=p/'evidence';out.mkdir(exist_ok=True);wav=out/'asr-timing.wav'
subprocess.run([runtime_path('REEL_FFMPEG'),'-nostdin','-y','-v','error','-i',str(p/'narration.mp3'),'-ar','16000','-ac','1','-c:a','pcm_s16le',str(wav)],check=True)
with wave.open(str(wav)) as f:audio=np.frombuffer(f.readframes(f.getnframes()),dtype=np.int16).astype(np.float32)/32768
model=WhisperModel('small.en',device='cpu',compute_type='int8');segments,info=model.transcribe(audio,language='en',word_timestamps=True)
words=[];text=[]
for seg in segments:
 text.append(seg.text)
 for w in seg.words or []:words.append({'text':w.word.strip(),'start':w.start,'end':w.end})
(out/'asr.json').write_text(json.dumps({'text':' '.join(text),'words':words,'model':'local faster-whisper small.en','purpose':'timing only'},indent=2))
