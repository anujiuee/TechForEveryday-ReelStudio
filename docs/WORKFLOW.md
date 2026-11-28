# Complete production workflow

![Workflow overview](images/workflow.png)

## Inputs and prerequisites

The operator supplies a brief, audience/language, duration, authorized sources and owned/licensed assets. Configure the private router and media runtimes using [SETUP.md](SETUP.md). No credentials belong in Git or prompts. Twelve roles are described in [AGENTS.md](AGENTS.md); they are responsibilities dispatched by the controller, not twelve permanently running processes.

## Stage-by-stage handoffs

| Stage | Responsible component | Evidence / output |
| --- | --- | --- |
| Brief and run setup | `controller.py`, policy | Job ID, durable state and research window |
| Discovery and selection | `discovery_tools.py`, scout, fact checker | Actual retrieval receipts, `discovery.json`, `brief.json`, `sources.md` |
| Creative planning | Scriptwriter, art director, packager | `narration.txt`, `script.md`, `visual_direction.md`, `packaging.json`, `storyboard.json`, `on_screen_text.json` |
| Independent script gate | `quality.py`, reviewer route | Signed review bound to current artifact/policy hashes |
| Voice and timing | `elevenlabs.py`, `asr.py`, `align.py` | Matching narration audio, canonical captions and measured timeline |
| Scene implementation | Bounded generation, `operations.py` | Editable TSX and local ComfyUI art; sandboxed Remotion renders |
| Inspection and review | Decode, DOM/text checks, independent AV/cover review | Master hash, actual detections, crop proofs and review receipts |
| Optional release | `publishing/`, explicit operator authorization | Upload receipt, processing state, cover acceptance and platform observations |
| Final delivery | `delivery.py`, contract validation | Complete editable project, master, thumbnail, copy, provenance and evidence |

## Branches, retries and final outputs

A fixture is an unpublished rehearsal: it cannot authorize voice or uploads, though running its planner can call the configured router. Preview and production jobs have different permissions. Model failure, incomplete research and an actual completed no-go decision are separate results.

Failed checks stop progress or trigger bounded repairs. Independent reviewers cannot approve their own creative output. Changed files invalidate their previous approval; matching voice can be reused for visual-only repairs. Checkpoints preserve the same job so retries do not become duplicate uploads.

For an authorized production release, the controller follows upload, processing and actual platform verification before final completion/package validation. A local review package is useful without authorizing publication, but it is not a completed production publication. The image groups package/release for readability; the detailed diagram below shows this boundary.

## Editable flow diagram

```mermaid
flowchart TD
    A[Operator brief and private setup] --> B[Fresh source discovery]
    B --> C[Primary evidence and topic selection]
    C --> D[Script / art direction / storyboard / canonical text]
    D --> E{Independent script review}
    E -->|Revise| D
    E -->|Pass| F[ElevenLabs voice and Whisper timing]
    F --> G[Remotion rendering in Bubblewrap]
    G --> H{Independent media and cover QA}
    H -->|Repair visuals; reuse matching voice| G
    H -->|Pass| I{Explicit publication authorization?}
    I -->|Yes; publisher configured| J[Official upload and processing checks]
    J --> K[Observed public player / grid review]
    K --> L[Final editable package and receipts]
    I -->|No| M[Local review package; no upload]
    B -->|Evidence / model unavailable| N[Checkpoint with recorded blocker]
    E -->|No valid reviewer| N
    H -->|Unresolved hard gate| N
```

## Architecture image and regeneration

![Architecture and artifacts](images/architecture.png)

Editable originals: [workflow SVG](images/workflow.svg), [architecture SVG](images/architecture.svg), and [Mermaid](workflow.mmd). Run `python scripts/render_diagrams.py` from the checkout to regenerate the two PNG/SVG pairs with Pillow. Keep the source, images and documentation consistent when changing the pipeline.

## Legacy recipe workflow

`reel-tools/fast/` is an explicitly selected Ollama workflow, separate from the controller. The standalone `cache-stampede` recipe is included. Create a folder with `python reel-tools/fast/new.py --recipe cache-stampede`. Draft/review requires the local model configured in those helpers. Before `prepare`, provide licensed `assets/fonts/display.ttf`, `body.ttf` and `LICENSE.txt`; install root Node packages, FFmpeg and faster-whisper. Its English timing adapter downloads its model on first use. This path has not received a fresh live voice/render benchmark; it is not a way around the controller's independent production gates.
