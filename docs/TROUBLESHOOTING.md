# Troubleshooting

| Symptom | Check and next step |
| --- | --- |
| Python imports fail | Activate the checkout's venv and install `python -m pip install -e .`. Run commands from the repository root. |
| Router key/config missing | Follow [SETUP.md](SETUP.md). Keep client JSON private and mode 600. Empty example inventories authorize no models. |
| Router responds but review fails | Verify actual-route metadata, exact provider/model identifiers, quota and modality support. Generic compatible endpoints may lack this contract. |
| ComfyUI checkpoint missing | Set `COMFYUI_DIR`, install an authorized compatible checkpoint, and match the helper's `MODEL` filename. |
| Media executable not found | Install FFmpeg/ffprobe and put them on PATH. Confirm your GPU/runtime separately. |
| QA or approval becomes stale | Preserve the previous files; review the changed inputs and produce new hash-bound evidence. Do not edit receipts to claim approval. |
| GitHub Actions does not run | The CI file is an optional template in `ci/`. Follow [activation instructions](../ci/README.md); publishing credentials need workflow permission. |

## Tech-specific checks

- Run `python reel-tools/doctor.py` for presence diagnostics. It does not prove provider capability or production readiness.
- Missing `@babel/parser` or Remotion packages: run `npm ci` from the repository root.
- Sandbox error: install/enable Bubblewrap and unprivileged user namespaces according to your host policy. Never disable isolation to bypass a failure.
- Browser bridge unavailable: the separately installed `browse` CLI/extension must support the documented protocol. Offline tests do not need a browser login.
- No free route: preserve the job checkpoint and inspect compact status. Do not activate paid fallback or lower review gates.
- Whisper timing: the inherited helper is English-specific; other languages need an appropriate multilingual adaptation.
- Legacy recipe fonts: provide your own licensed `display.ttf`, `body.ttf` and accompanying `LICENSE.txt` under ignored `assets/fonts/`.
