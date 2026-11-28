#!/usr/bin/env python3
"""Read-only installation diagnostics; never load credentials or call providers."""
from pathlib import Path
from public_runtime import runtime_path
import json, os, shutil
ROOT=Path(__file__).resolve().parents[1]
checks={key: bool(shutil.which(runtime_path(key))) for key in ['REEL_NODE','REEL_FFMPEG','REEL_FFPROBE','REEL_CHROMIUM','REEL_BROWSE']}
checks['bubblewrap']=bool(shutil.which('bwrap'))
checks['node_packages']={name:(ROOT/'node_modules'/name/'package.json').is_file() for name in ['remotion','@remotion/cli','@remotion/renderer','@remotion/bundler','@babel/parser']}
checks['router_client_present']=Path(runtime_path('REEL_ROUTER_CLIENT')).is_file()
checks['router_inventory_present']=Path(runtime_path('REEL_ROUTER_INVENTORY')).is_file()
checks['voice_key_present']=bool(os.environ.get('ELEVENLABS_API_KEY')) or (Path.home()/'.config/reel-tools/elevenlabs.key').is_file()
checks['voice_id_configured']=bool(os.environ.get('ELEVENLABS_VOICE_ID'))
checks['comfyui_directory']=Path(runtime_path('COMFYUI_DIR')).is_dir()
checks['scope']='Presence only; model capability, media quality, voice rights and publication remain unverified.'
print(json.dumps(checks,indent=2))
