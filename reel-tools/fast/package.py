"""Package existing local assets without another language-model call."""
import hashlib,json
from pathlib import Path

def package(project,metrics):
    project=Path(project);story=json.loads((project/'src/story.json').read_text());plan=story['plan'];timeline=story['timeline'];brief=json.loads((project/'brief.json').read_text())
    def write(name,text):
        p=project/name
        if not p.exists():p.write_text(text)
    def stamp(frame):
        ms=round(frame/30*1000);h,ms=divmod(ms,3600000);m,ms=divmod(ms,60000);s,ms=divmod(ms,1000)
        return f'{h:02}:{m:02}:{s:02},{ms:03}'
    write('subtitles.srt','\n\n'.join(f'{i+1}\n{stamp(c["start"])} --> {stamp(c["end"])}\n'+' '.join(w['text'] for w in c['words']) for i,c in enumerate(timeline['captions']))+'\n')
    write('script.md','# '+plan['title']+'\n\n'+'\n\n'.join('## '+s['heading']+'\n\n'+s['narration'] for s in plan['scenes'])+'\n')
    sources='\n'.join('- ['+s.get('claim',s['url'])+']('+s['url']+')' for s in brief['sources'])
    write('sources.md','# Primary sources\n\n'+sources+'\n\nIllustrative mechanism; diagram quantities are not measured benchmarks.\n')
    copy=plan['scenes'][0]['narration']+'\n\n'+plan['scenes'][-1]['narration']
    write('instagram_caption.txt',copy+'\n\n#SystemDesign #BackendEngineering\n')
    write('youtube_title_description.txt',plan['title']+'\n\n'+copy+'\n\nSources:\n'+sources+'\n')
    hashes={str(p.relative_to(project)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [project/'video_master.mp4',project/'thumbnail.jpg',project/'public/narration.mp3',project/'src/index.tsx',project/'src/story.json']}
    report={'mode':'fast local production','script_model':'local Qwen, see writer-metrics.json','voice_model':'ElevenLabs eleven_multilingual_v2, configured voice','render':'Local Remotion + FFmpeg','captions':'Local Whisper tiny.en q8 timing; canonical words','voice_reused':True,'timings':metrics,'sha256':hashes,'unassessed':['Direct voice listening','Physical phone playback','Processed platform preview'],'quality_note':'Export checks and automated packaging do not certify semantic/visual quality; orchestrator review is separate.'}
    (project/'worker-manifest.json').write_text(json.dumps(report,indent=2)+'\n')
    write('production_manifest.json',json.dumps(report,indent=2)+'\n')
    write('qa_report.md','# Automated export checks\n\nSee export-check.json for measured media properties and full decode result. Review actual frames, timing and meaning separately. Direct listening, physical-phone playback and processed platform output are unassessed.\n')
