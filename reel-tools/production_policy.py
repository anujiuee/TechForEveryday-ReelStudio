"""Shared production rules for local tools; no model or credential access."""
import hashlib
import os
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / 'agent-prompts/production-policy.json'

def policy():
    value = json.loads(POLICY_PATH.read_text())
    value['voice']['voice_id'] = os.environ.get('ELEVENLABS_VOICE_ID') or value['voice']['voice_id']
    return value

def policy_hash():
    return hashlib.sha256(json.dumps(policy(), sort_keys=True, separators=(',', ':')).encode()).hexdigest()

def validate_duration(seconds, brief=None, request=None):
    rules = policy()['duration']; brief = brief or {}; request = request or {}
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds):
        raise ValueError('Duration must be a finite number')
    maximum = rules['maximum_seconds_exclusive']
    if request.get('duration_policy') == rules['legacy_short_policy']:
        maximum = min(maximum, rules['preferred_ai_news_maximum_exclusive'])
    if not rules['minimum_seconds'] <= seconds < maximum:
        raise ValueError(f'Duration outside supported {rules["minimum_seconds"]}..<{maximum}s window')
    for key in rules['brief_cap_fields']:
        if key in brief:
            cap = brief[key]
            if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not math.isfinite(cap) or seconds > cap:
                raise ValueError('Duration exceeds or misstates explicit brief cap')
    return seconds

def validate_text_plan(project):
    project = Path(project)
    data = json.loads((project / 'on_screen_text.json').read_text())
    board = json.loads((project / 'storyboard.json').read_text())
    scenes = data.get('scenes', []) if isinstance(data, dict) else []
    expected = [s.get('id') for s in board.get('scenes', [])]
    if not scenes or any(not isinstance(x, str) or not x for x in expected) or len(set(expected)) != len(expected):
        raise ValueError('Canonical text needs nonempty unique storyboard scene IDs')
    if [s.get('id') for s in scenes] != expected:
        raise ValueError('Canonical text scenes differ from storyboard order')
    for scene in scenes:
        texts = scene.get('texts')
        if not isinstance(texts, list) or not texts or any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError('Canonical scene text must be explicit nonempty strings')
    return data

def required_delivery_files(production=True):
    rules = policy()['delivery']
    return rules['required_files'] + (rules['production_required_files'] if production else [])

def validate_delivery(project, production=True):
    root = Path(project).resolve(); missing = []
    for name in required_delivery_files(production):
        p = root / name
        if p.is_symlink() or not p.resolve().is_relative_to(root) or not p.is_file() or not p.stat().st_size:
            missing.append(name)
    if missing:
        raise ValueError('Delivery contract incomplete: ' + ', '.join(missing))
    return required_delivery_files(production)
