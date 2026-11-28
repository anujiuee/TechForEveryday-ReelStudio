# Setup, configuration and limits

Use Python 3.10+ and Node.js 20+ on Linux. Install FFmpeg/ffprobe, Chromium and Bubblewrap with your operating system package manager. Follow the README's venv and npm commands. `npm ci` can reproduce the included lockfile. Generated code must remain isolated; do not disable the sandbox to make a failing job pass.

## Private router configuration

These tools integrate with a local FreeLLM router at `http://127.0.0.1:3001/v1`; the router server is a separate prerequisite and is not bundled. A generic OpenAI-compatible endpoint alone is insufficient: responses must include `_routed_via.platform` and `_routed_via.model`, usage and complete `finish_reason`, with authorized actual routes. Profiles such as `auto:reelstudio` must exist on that server. Configure free routes and provider credentials there privately. This repository does not provision provider accounts or guarantee free availability.

1. Create `~/.config/reelstudio/` with mode 700.
2. Copy `examples/router-client.example.json` there as `router-client.json`, replacing the placeholder with your local router key. Set mode 600.
3. Create `router-inventory.json` from the example and add only routes you have authorized, in the form `{"platform":"provider-name","model":"exact-provider-model-id"}` in its `routes` array. The example is intentionally empty; it cannot authorize inference until you configure it.
4. Export `REEL_ROUTER_CLIENT` and `REEL_ROUTER_INVENTORY` if you use other locations. The optional `REEL_ROUTER_CATALOG` is a read-only router SQLite catalog with `models(platform,model_id,enabled,supports_vision,context_window,tpm_limit)`. No database is distributed.
5. Route/model names in source are inherited candidates, not guarantees of availability. Update them to the exact names configured by your router; validate text, vision and full audio/video capability separately. News transport has a fixed `CANDIDATES` map; tech selects authorized inventory pins.

Copy `.env.example` to `.env` privately if useful, edit it, then export it in a trusted shell with `set -a; . ./.env; set +a`. Python does not load it automatically. Do not commit the result. Keep provider keys out of the inventory, prompts and receipts.

## Local artwork

Install ComfyUI separately, create its Python environment and place a checkpoint you are licensed to use in `models/checkpoints/`. Export `COMFYUI_DIR` to its installation directory. The inherited helper expects `DreamShaperXL_Lightning-SFW.safetensors`; edit its `MODEL` constant if your checkpoint differs. The helper uses loopback port 8188. Check model compatibility and GPU memory before a real run. No checkpoint or third-party artwork is bundled.

## Voice, browser and runtime paths

Export `ELEVENLABS_API_KEY` and `ELEVENLABS_VOICE_ID` for your own account and licensed voice. The legacy private key file `~/.config/reel-tools/elevenlabs.key` is also supported. The policy reads the exported voice ID, matching the narration adapter. Set the voice name in `agent-prompts/production-policy.json` for readable documentation. The original operator's voice ID and account are excluded. Confirm voice usage rights before production.

| Environment variable | Default / purpose |
| --- | --- |
| `REEL_NODE` | `node` from PATH |
| `REEL_NODE_MODULES` | Repository `node_modules/` |
| `REEL_FFMPEG`, `REEL_FFPROBE` | Resolved executables from PATH |
| `REEL_CHROMIUM` | `chromium` from PATH; use an absolute executable path |
| `REEL_CHROMIUM_DIR` | Chromium executable's directory for sandbox mounts |
| `REEL_ASR_PYTHON` | Current Python interpreter with faster-whisper |
| `REEL_PUBLISHER_PYTHON` | Current Python interpreter with publisher dependencies |
| `REEL_STATE_DIR` | `~/.local/share/techforeveryday-controller` |
| `REEL_BROWSE` | `browse` CLI from PATH |
| `REEL_INSTAGRAM_HANDLE` | Your account handle, optional public-grid verification |
| `REEL_YOUTUBE_CHANNEL_ID` | Your channel ID, optional public-grid verification |

Browser evidence requires the separately installed authenticated `browse` CLI and compatible extension/protocol (`tabs` and `execute`). It is an external integration, not bundled here. Full controller production can block without it; fixture and offline tests remain useful. Puppeteer/Chromium capture and browser account checks are distinct tools.

Local ASR uses faster-whisper `small.en` for English timing; it downloads model files on first use. Hindi or other-language production needs a multilingual model/language adaptation and timing validation. Do not assume the English helper covers all languages.

## Optional publishing

Publishing is disabled by absence of a private enabled publisher configuration. This distribution carries no standing approval. Review `reel-tools/publishing/common.py`, `auth.py` and `platforms.py` before enabling.

Use `examples/publisher-config.example.json` as a schema starting point at `~/.config/techforeveryday-publisher/config.json`. Fill your channel, username, playlist mapping and an authorization timestamp corresponding to your own explicit decision; leave `enabled` false while configuring. Google OAuth desktop credentials belong in `youtube-client.json` in that private directory. The auth CLI provides the connection commands (`python reel-tools/publishing/auth.py --help`). Meta credentials and callback configuration depend on the login mode. Tokens remain private; the worker maintains its own state outside Git.

Official platform APIs, account access, permissions, thumbnails, playlists and processing must be checked with your accounts. No OAuth app credentials, tokens, tunnel session, service registration or platform approval is shipped. There is no automatic service installation. Do not enable publishing to test a fixture or historical reel.

## Current validation boundaries

Offline tests exercise contracts, review/recovery logic, routing and upload guards with synthetic data. They do not prove a fresh end-to-end production reel, commercial voice rights, live provider availability or successful publication. A high score cannot override a failed hard check. Failed models must checkpoint with truthful evidence; no automatic paid/OpenAI/local-Qwen fallback is configured.
