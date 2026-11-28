"""Private local state and release validation for the official API publisher."""
import hashlib
import json
import os
import sqlite3
import subprocess
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'reel-tools'))
from production_policy import validate_duration,policy
CONFIG = Path.home()/'.config/techforeveryday-publisher'
STATE = Path.home()/'.local/share/techforeveryday-publisher'

def private_dir(path):
    path.mkdir(parents=True, exist_ok=True)
    path.chmod(0o700)
    return path

def save(path, data):
    private_dir(path.parent)
    temp = path.with_name(path.name+'.tmp')
    fd = os.open(temp, os.O_WRONLY|os.O_CREAT|os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as output:
        json.dump(data, output, indent=2)
        output.write('\n')
    temp.chmod(0o600)
    temp.replace(path)

def read(path):
    return json.loads(path.read_text())

def sha(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            digest.update(chunk)
    return digest.hexdigest()

def config():
    return read(CONFIG/'config.json')

def database():
    private_dir(STATE)
    db = sqlite3.connect(STATE/'queue.sqlite3', timeout=30)
    (STATE/'queue.sqlite3').chmod(0o600)
    db.row_factory = sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS uploads (
        id INTEGER PRIMARY KEY, project TEXT NOT NULL, master_sha TEXT NOT NULL,
        platform TEXT NOT NULL, account TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending',
        detail TEXT NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0,
        next_try REAL NOT NULL DEFAULT 0, updated REAL NOT NULL,
        UNIQUE(master_sha,platform,account))''')
    db.commit()
    return db

REQUIRED = ['video_master.mp4', 'thumbnail.jpg', 'narration.txt', 'subtitles.srt',
            'instagram_caption.txt', 'youtube_title_description.txt']
GATES = ['facts_verified', 'script_review', 'canonical_captions', 'visual_review',
         'audio_review', 'safe_area_review', 'rights_review']

def validate_release(project, cfg=None, probe=True):
    cfg = cfg or config()
    project = Path(project).resolve()
    if not project.is_relative_to(ROOT/'reels'):
        raise ValueError('Only projects in the reels directory can enter this queue')
    request = read(project/'publish-request.json')
    if request.get('publish') is not True or request.get('preview') is not False:
        raise ValueError('Project is a preview or is not opted into publication')
    if request.get('created_at', 0) < cfg['authorized_from']:
        raise ValueError('Older reels are excluded from automatic publication')
    if request.get('content_type') not in cfg['youtube']['playlists']:
        raise ValueError('A supported locked content_type is required')
    for name in ['made_for_kids', 'contains_synthetic_media']:
        if not isinstance(request.get(name), bool):
            raise ValueError('Producer must set the '+name+' disclosure')
    receipt = read(project/'release-qa.json')
    if receipt.get('approved') is not True or receipt.get('score', 0) <= policy()['quality']['overall_strictly_above']:
        raise ValueError('Release QA must approve the actual final assets above 9/10')
    categories = receipt.get('category_scores', {})
    if not categories or min(categories.values()) < policy()['quality']['category_minimum']:
        raise ValueError('Release QA category score is missing or below 8.5')
    if any(receipt.get('checks', {}).get(gate) is not True for gate in GATES):
        raise ValueError('Required release QA evidence is incomplete')
    for gate in GATES:
        relative_receipt_path = receipt.get('evidence', {}).get(gate)
        if not isinstance(relative_receipt_path,str) or not relative_receipt_path:
            raise ValueError('Missing local evidence for '+gate)
        # The stored value is a full project-relative filename, not the literal directory "evidence".
        resolved_receipt_file=project.joinpath(relative_receipt_path).resolve()
        if not resolved_receipt_file.is_relative_to(project) or not resolved_receipt_file.is_file():
            raise ValueError('Missing local evidence for '+gate)
    for name in REQUIRED+['publish-request.json']:
        path = project/name
        if path.is_symlink() or not path.is_file() or receipt.get('sha256', {}).get(name) != sha(path):
            raise ValueError('Release QA does not match '+name)
    for name in ['instagram_caption.txt', 'youtube_title_description.txt']:
        text = (project/name).read_text().strip()
        if not text or '11.ai' in text.lower():
            raise ValueError('Missing copy or prohibited public provider text')
    title = (project/'youtube_title_description.txt').read_text().splitlines()[0]
    if not 1 <= len(title) <= 100 or len((project/'instagram_caption.txt').read_text()) > 2200:
        raise ValueError('Platform copy is outside its length limit')
    if probe:
        data = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
            'format=duration:stream=codec_type,width,height,r_frame_rate', '-of', 'json', str(project/'video_master.mp4')]))
        video = next(s for s in data['streams'] if s['codec_type']=='video')
        actual = float(data['format']['duration'])
        brief=read(project/'brief.json') if (project/'brief.json').exists() else {}
        validate_duration(actual,brief,request)
        if (video.get('width'),video.get('height'),video.get('r_frame_rate')) != (1080,1920,'30/1'):
            raise ValueError('Expected a 1080x1920 30fps master')
        if not any(s['codec_type']=='audio' for s in data['streams']):
            raise ValueError('Missing narration audio')
        subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(project/'video_master.mp4'),'-f','null','-'], check=True, timeout=180)
    return request, sha(project/'video_master.mp4')

def enqueue(project):
    cfg = config()
    if not cfg.get('enabled'):
        return {'state':'disabled'}
    request, fingerprint = validate_release(project, cfg)
    with database() as db:
        for platform, account in [('instagram',cfg['instagram']['username']),('youtube',cfg['youtube']['channel_id'])]:
            db.execute('INSERT OR IGNORE INTO uploads(project,master_sha,platform,account,updated) VALUES(?,?,?,?,?)',
                (str(Path(project).resolve()), fingerprint, platform, account, time.time()))
    return {'state':'queued', 'platforms':['instagram','youtube'], 'master_sha256':fingerprint}

def after_generation(project):
    """Called by producers; an export alone never creates a passing QA receipt."""
    if not (CONFIG/'config.json').exists() or not config().get('enabled'):
        return
    project = Path(project)
    try:
        result = enqueue(project)
    except (ValueError, FileNotFoundError, KeyError, StopIteration) as exc:
        result = {'state':'awaiting_release_qa', 'reason':str(exc)}
    save(project/'publishing-status.json', result)

def opt_in_new_project(project, content_type):
    """Record the standing user authorization for a newly created production job."""
    if not (CONFIG/'config.json').exists() or not config().get('enabled'):
        return
    if content_type not in config()['youtube']['playlists']:
        return
    path=Path(project)/'publish-request.json'
    if not path.exists():
        save(path, {'publish':True,'preview':False,'created_at':time.time(),
            'content_type':content_type,'authorization':'Explicit operator authorization in private publisher configuration',
            'made_for_kids':False,'contains_synthetic_media':True,
            'disclosure_basis':'Conservative disclosure for synthetic configured voice narration; release QA must verify actual assets'})
