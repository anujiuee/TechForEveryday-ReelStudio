"""English timing adapter for the explicitly selected legacy recipe workflow."""
import argparse, json
from pathlib import Path

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path)
    args=parser.parse_args()
    from faster_whisper import WhisperModel
    model=WhisperModel('small.en',device='cpu',compute_type='int8')
    segments,_=model.transcribe(str(args.project/'public/narration.wav'),language='en',word_timestamps=True)
    text=[];chunks=[]
    for segment in segments:
        text.append(segment.text)
        chunks.extend({'text':word.word.strip(),'timestamp':[word.start,word.end]} for word in segment.words or [])
    (args.project/'asr.json').write_text(json.dumps({'text':' '.join(text),'chunks':chunks},indent=2)+'\n')
if __name__=='__main__':main()
