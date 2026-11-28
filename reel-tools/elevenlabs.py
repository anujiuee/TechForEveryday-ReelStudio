#!/usr/bin/python3
"""configured voice narration client. The API credential is never returned to the agent."""
import argparse
import os
import json
from pathlib import Path
import urllib.error
import urllib.request

KEY = Path.home() / '.config/reel-tools/elevenlabs.key'
VOICE = os.environ.get('ELEVENLABS_VOICE_ID', 'YOUR_ELEVENLABS_VOICE_ID')


def request(route, payload=None):
    headers = {'xi-api-key': (os.environ.get('ELEVENLABS_API_KEY') or KEY.read_text().strip())}
    data = None
    if payload is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(payload).encode()
    req = urllib.request.Request('https://api.elevenlabs.io/v1/' + route,
                                 headers=headers, data=data)
    try:
        with urllib.request.urlopen(req, timeout=180) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        # Response bodies contain API error details, never request headers.
        raise SystemExit(f'ElevenLabs returned HTTP {error.code}; provider body suppressed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--text-file', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--model', default='eleven_multilingual_v2')
    args = parser.parse_args()
    if args.check:
        voice = json.loads(request('voices/' + VOICE))
        models = json.loads(request('models'))
        print(json.dumps({'voice': voice['name'], 'voice_id': VOICE,
                          'tts_models': [m['model_id'] for m in models
                                         if m.get('can_do_text_to_speech')]}))
        return
    if not args.text_file or not args.output:
        parser.error('--text-file and --output are required')
    text = args.text_file.read_text().strip()
    if not 1 <= len(text) <= 5000:
        parser.error('Use 1–5,000 characters per narration request')
    if args.output.exists():
        parser.error('Output exists; reuse it or choose another path to avoid repeated credit use')
    audio = request('text-to-speech/' + VOICE + '?output_format=mp3_44100_128', {
        'text': text, 'model_id': args.model,
        'voice_settings': {'stability': 0.5, 'similarity_boost': 0.75,
                           'style': 0.15, 'use_speaker_boost': True}})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(audio)
    meta = {'provider': 'ElevenLabs', 'voice_id': VOICE,
            'model': args.model, 'characters': len(text),
            'audio': str(args.output.resolve()), 'bytes': len(audio)}
    args.output.with_suffix('.voice.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta))


if __name__ == '__main__':
    main()
