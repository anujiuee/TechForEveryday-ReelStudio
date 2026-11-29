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
| Pre-voice gates | `quality.py`, reviewer route, rights preflight | Reviewed roughs and pilot, signed script review and voice rights evidence |
| Voice and timing | `elevenlabs.py`, `asr.py`, `align.py` | Matching narration audio, canonical captions and measured timeline |
| Scene implementation | Bounded generation, `operations.py` | Editable TSX and local ComfyUI art; sandboxed Remotion renders |
| Inspection and review | Decode, DOM/text and bounds checks, independent AV, cover and final-copy reviews | Master hash, actual detections, crop proofs and review receipts |
| Authorized release | `publish`, `wait_publication` | Existing upload jobs, public URLs, copy readbacks and YouTube processing and cover acceptance |
| Platform verification | `verify_platforms`, independent platform review | Observed player and grid evidence tied to the released assets |
| Production delivery | `package`, `finish` | Editable project archive with master, cover, copy, provenance and verified platform outcomes |

## Branches, retries and final outputs

A fixture is an unpublished rehearsal: it cannot authorize voice or uploads, though running its planner can call the configured router. Preview and production jobs have different permissions. The controller records a blocker for an unavailable dependency or unresolved gate. The discovery validator requires adequate reviewed research to record `NO_GO`.

Failed checks stop progress or trigger bounded repairs. Independent reviewers cannot approve their own creative output. Changed files invalidate their previous approval; matching voice can be reused for visual-only repairs. Checkpoints preserve the same job so retries do not become duplicate uploads.

The master, cover, copy and local review evidence are available in the project directory before release. Pause with those files when no release is authorized. For a production run, the controller’s final archive and completion status require both platform results, the player and grid observations, and a passing independent platform review.

Keep upload acceptance, processing, cover acceptance and visible playback as separate checks. Resume the existing job when processing is pending. The production manifest reports human listening and physical-phone playback as unassessed. Record any separate human checks alongside the release evidence.

## Editable flow diagram

```mermaid
flowchart TD
    A["Initialize job with brief and private setup"] --> MODE{"Job mode"}
    MODE -->|Fixture| F["Run the fixture check, repair and recheck"]
    F --> FP["Unpublished preview completion"]
    MODE -->|Production| B["Scan, search and retrieve primary sources"]
    B --> C{"Independent discovery decision"}
    C -->|Verified NO_GO| NG["Record no eligible topic after adequate research"]
    C -->|Evidence or reviewer blocked| X["Save the blocker and current job state"]
    C -->|PROCEED| D["Write script, storyboard, cover concept and exact screen text"]
    D --> E{"Roughs, pilot, script review and voice rights pass?"}
    E -->|Repair| D
    E -->|Pass| G["Reuse or generate ElevenLabs narration and align canonical captions"]
    G --> H["Render master and cover in the sandbox"]
    H --> I{"Media, cover and final copy pass independent review?"}
    I -->|Repair visuals; retain matching voice| H
    I -->|Unresolved finding| X
    I -->|Pass| J{"Exact release assets explicitly authorized?"}
    J -->|Pause| L["Retain local assets and receipts for review"]
    J -->|Yes| K["Enqueue official uploads and wait for processing"]
    K -->|Pending| P["Resume existing publisher jobs"]
    P --> K
    K -->|Readbacks complete| M["Inspect actual players and grids, then review observations"]
    M -->|Issue| X
    M -->|Pass| N["Package the editable project, evidence and platform results"]
    N --> O["Finish production job"]
```

## Architecture image and regeneration

![Architecture and artifacts](images/architecture.png)

Open the [workflow SVG](images/workflow.svg), [architecture SVG](images/architecture.svg) or [Mermaid source](workflow.mmd) for editable versions. Run `python scripts/render_diagrams.py` to regenerate the PNG/SVG pairs with Pillow after changing the diagram labels.

## Legacy recipe workflow

`reel-tools/fast/` is an explicitly selected Ollama workflow, separate from the controller. The standalone `cache-stampede` recipe is included. Create a folder with `python reel-tools/fast/new.py --recipe cache-stampede`. Draft/review requires the local model configured in those helpers. Before `prepare`, provide licensed `assets/fonts/display.ttf`, `body.ttf` and `LICENSE.txt`; install root Node packages, FFmpeg and faster-whisper. Its English timing adapter downloads its model on first use. This path has not received a fresh live voice/render benchmark; it is not a way around the controller's independent production gates.
