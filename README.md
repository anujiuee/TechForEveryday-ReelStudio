# Tech for Everyday · ReelStudio

An AI-assisted studio for evidence-first vertical tech explainers and news reels. A local controller coordinates research, writing, art direction, narration, Remotion rendering and independent review through a configurable FreeLLM router.

**Status:** developer toolkit extracted from a local production setup. Offline tests cover controller and release safeguards; a fresh installation still needs provider, browser, media and optional publisher integration checks. This is not a one-key hosted service.

## Highlights

- Twelve documented production roles, with a bounded planner and durable checkpoints.
- Primary-source research, original event freshness and distinct-topic selection.
- Independent script/media reviews, signed receipts and artifact hashes.
- ElevenLabs voice reuse, canonical timed captions and exact on-screen-text checks.
- 1080 × 1920 output, editable Remotion projects and a defined delivery manifest.
- Optional official YouTube/Instagram publisher with duplicate-upload guards.
- No automatic paid model fallback; actual provider usage and failures are recorded.

## Quick start

Linux, Python 3.10+, Node.js/npm, FFmpeg/ffprobe, Chromium and Bubblewrap are required for the full tech workflow. Model and voice accounts are configured separately.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
npm install
python reel-tools/doctor.py
python -m unittest discover -s reel-tools/controller -p 'test_*.py'
python -m unittest discover -s reel-tools/publishing -p 'test_*.py'
node --test reel-tools/controller/test-text-integrity.mjs
```

Start with an unpublished fixture after configuring the router:

```bash
python reel-tools/controller/controller.py init --fixture
python reel-tools/controller/controller.py run JOB_ID --max-steps 1
python reel-tools/controller/controller.py status JOB_ID
```

The fixture can call your router. It is excluded from voice spending and uploads. Replace `JOB_ID` with the returned identifier. After configuring and validating the full toolchain, `launch --production` starts the detached supervisor; `status JOB_ID` and `resume JOB_ID` inspect/resume the same job. Production may spend voice credits. Set up publishing only if you intend to publish and have explicitly authorized it.

## Configure your own installation

See [setup and required keys](docs/SETUP.md), [all agent roles and how they cooperate](docs/AGENTS.md), [security](SECURITY.md) and [third-party terms](THIRD_PARTY_NOTICES.md).

| Item | Required for | Configuration |
| --- | --- | --- |
| Local FreeLLM router | Planner, writing and independent review | Private client JSON and authorized route inventory |
| ElevenLabs key and licensed voice ID | Final narration | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` |
| ComfyUI installation/checkpoint | Local artwork | `COMFYUI_DIR` |
| Chromium and Bubblewrap | Browser inspection and isolated generated code | `REEL_CHROMIUM`, installed `bwrap` |
| Whisper model/runtime | Audio timing | Python dependency and downloaded model |
| Platform OAuth/account configuration | Optional publishing only | Private publisher files outside Git |

Keys alone are insufficient: the FreeLLM router must support the routing metadata contract, installed local media tools must work, and all review gates must pass. Provider availability, quotas and permitted voices vary by account.

## Repository map

- `reel-tools/controller/`: planning, routing, evidence, sandbox, review and recovery.
- `reel-tools/publishing/`: optional official-API uploader and release validators.
- `reel-tools/starter/`: editable Remotion scene template.
- `reel-tools/fast/`: legacy, explicitly selected Ollama/recipe helpers.
- `agent-prompts/`: stage guides and shared production policy.
- `examples/`: placeholder configuration, never real credentials.

Generated reels, account identities, local databases, private journals, prior approvals, browser sessions and reference media are excluded. The public policy grants no publication permission. See [contributing](CONTRIBUTING.md). Original source is MIT licensed; dependencies and assets retain separate terms.

## Continuous integration

The offline checks are available in [ci/checks.yml](ci/checks.yml). See [activation instructions](ci/README.md) to enable them in GitHub Actions.
