#!/usr/bin/python3
"""Small deterministic helpers for the local chat agent's Remotion projects."""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request
import sys

ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / 'node_modules'
NODE = Path(shutil.which('node') or 'node')
ENV = {**os.environ, 'PATH': str(NODE.parent) + ':' + str(Path.home() / '.local/bin')
       + ':/usr/local/bin:/usr/bin:/bin'}


def run(args, cwd):
    subprocess.run([str(a) for a in args], cwd=cwd, env=ENV, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init', 'render', 'still', 'check', 'release-gpu'])
    parser.add_argument('project', type=Path, nargs='?')
    parser.add_argument('--content-type', choices=['ai_update','architecture_explainer'])
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--composition', default='Reel')
    parser.add_argument('--frame', type=int, default=30)
    args = parser.parse_args()
    if args.action == 'release-gpu':
        tags = json.load(urllib.request.urlopen('http://127.0.0.1:11434/api/ps'))
        for model in tags['models']:
            req = urllib.request.Request('http://127.0.0.1:11434/api/generate',
                data=json.dumps({'model':model['name'],'keep_alive':0}).encode(),
                headers={'Content-Type':'application/json'})
            urllib.request.urlopen(req, timeout=60).close()
        print('Ollama GPU memory released. The next chat message reloads the local model.')
        return
    if not args.project:
        parser.error('project folder is required')
    project = args.project.resolve()
    if args.action == 'init':
        is_new_project = not project.exists()
        project.mkdir(parents=True, exist_ok=True)
        (project / 'public').mkdir(exist_ok=True)
        (project / 'src').mkdir(exist_ok=True)
        modules = project / 'node_modules'
        if not modules.exists():
            modules.symlink_to(DEPS, target_is_directory=True)
        for name in ['index.tsx', 'Scene.tsx']:
            target = project / 'src' / name
            if not target.exists():
                shutil.copyfile(ROOT / 'reel-tools/starter' / name, target)
        config = project / 'project.json'
        if not config.exists():
            config.write_text(json.dumps({'fps': 30, 'durationInFrames': 1950,
                'audio': '', 'autoDuration': True}, indent=2)+'\n')
        if is_new_project and args.content_type and not args.preview:
            sys.path.insert(0, str(ROOT/'reel-tools/publishing'))
            from common import opt_in_new_project
            opt_in_new_project(project, args.content_type)
        print(f'Project ready: {project}. Edit src/Scene.tsx for custom art; preserve src/index.tsx. Set timing in project.json.')
    elif args.action in ['render', 'still']:
        entry = project / 'src/index.tsx'
        if not entry.exists():
            raise SystemExit('Missing src/index.tsx. The local agent must create the animation first.')
        config_path = project / 'project.json'
        if config_path.exists():
            config = json.loads(config_path.read_text())
            audio = next((project / 'public' / f for f in ['narration.mp3', 'narration.wav']
                          if (project / 'public' / f).exists()), None)
            if audio:
                config['audio'] = audio.name
                if config.get('autoDuration', True):
                    duration = float(subprocess.check_output(['ffprobe', '-v', 'error',
                        '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', str(audio)], env=ENV))
                    config['durationInFrames'] = math.ceil((duration + .4) * config['fps'])
                config_path.write_text(json.dumps(config, indent=2)+'\n')
        cli = DEPS / '@remotion/cli/remotion-cli.js'
        command = [NODE, cli, args.action, entry, args.composition]
        if args.action == 'render':
            command += [project / 'video_master.mp4', '--codec=h264', '--crf=17',
                        '--pixel-format=yuv420p', '--concurrency=2']
        else:
            command += [project / 'thumbnail.png', f'--frame={args.frame}']
        run(command, project)
        if args.action == 'still':
            from PIL import Image
            with Image.open(project / 'thumbnail.png') as img:
                img.convert('RGB').save(project / 'thumbnail.jpg', quality=95, subsampling=0)
    else:
        video = project / 'video_master.mp4'
        run(['ffmpeg', '-v', 'error', '-i', video, '-f', 'null', '-'], project)
        probe = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
             'format=duration:stream=codec_type,codec_name,width,height,r_frame_rate',
             '-of', 'json', str(video)], env=ENV))
        streams = probe['streams']
        pictures = [s for s in streams if s['codec_type'] == 'video']
        speech = [s for s in streams if s['codec_type'] == 'audio']
        problems = []
        if len(pictures) != 1 or (pictures[0].get('width'), pictures[0].get('height')) != (1080, 1920):
            problems.append('Expected one 1080x1920 video stream')
        if pictures and pictures[0].get('r_frame_rate') != '30/1':
            problems.append('Expected 30fps')
        if not speech:
            problems.append('Narration audio stream is missing')
        if not 0 < float(probe['format']['duration']) < 90:
            problems.append('Duration must be positive and strictly under 90 seconds')
        report = {'decode_passed': True, 'probe': probe, 'problems': problems,
                  'visual_review': 'Requires inspection of actual frames and motion',
                  'listening': 'Not assessed by this helper'}
        (project / 'export-check.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report, indent=2))
        if problems:
            raise SystemExit('Export checks failed: ' + '; '.join(problems))
        if (project/'publish-request.json').exists():
            sys.path.insert(0, str(ROOT/'reel-tools/publishing'))
            from common import after_generation
            after_generation(project)


if __name__ == '__main__':
    main()
