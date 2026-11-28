# Animation production guide

Validate repair schemas before applying generated patches: an array of [old,new] pairs differs from objects with old/new fields. Reject empty or ambiguous targets and check exact match counts; never treat field names as search text. Compile and pilot after each bounded repair. Inspect installed font faces and rendered typography for silent fallback. Explicitly preserve 30fps when assembling segments and probe the final export after concatenation.

Use this guide after the story mechanism and visual direction are selected. It teaches production decisions; it does not prescribe one visual style.

## Renderer routing

- **Remotion — default final compositor.** Use for deterministic frame-based editing, scene sequencing, captions, diagrams, narration, music/SFX and the 1080×1920 export. Keep timing derived from `fps` and named narration beats.
- **GSAP — optional choreography layer.** Use for complex DOM/SVG sequences, reusable timelines, morphing or staggered data-flow prototypes. Prefer one timeline with labels and defaults over chains of delays. Animate transforms and opacity when possible. Render the result deterministically before compositing; a live web preview is not the deliverable.
- **Three.js — optional spatial layer.** Use when depth is explanatory: a request crossing regions, a 3D dependency graph, a model/agent space, a quantum-state metaphor or a camera move through a system. Keep text and critical labels in the 2D composition layer. Cap rendering cost and avoid decorative particles or camera movement that compete with the narration.

Select the lightest approach that makes the mechanism easier to understand. Record the reason. A renderer name, shader or 3D object is not a quality signal.

## Motion language

Build each beat as **entrance → readable hold → meaningful change → payoff → exit**. Start motion in the opening half-second when it strengthens the hook. Use a small stagger for related words, nodes or cards so the viewer sees their order. Give the viewer time to read before the next state. Exits, when present, should usually be quicker than entrances.

Use easing that matches the event: a confident deceleration for arriving elements, a restrained spring for emphasis, and a sharper acceleration for departure. Avoid default linear interpolation except for physically continuous progress where constant speed carries meaning. Derive all durations from `fps` or seconds converted through `fps`; avoid scattered literal frame numbers.

Animate the explanation itself. Examples:

- a request enters a queue and receives an idempotency key;
- two buyers contend for one seat and one lock succeeds;
- a payment creates ledger entries before the UI shows success;
- an AI agent drafts, a second agent reviews, and evidence changes the decision;
- a cache hit bypasses the database while a miss populates it.

Subtle background motion is optional. Do not make every idle element float, pulse or breathe. Reserve motion contrast for the current teaching point.

## Visual and audio integration

Treat narration as the timing spine. Attach scene labels to actual audio timestamps and align visible state changes with the relevant spoken phrase. Use sound effects only when they clarify an event, at a level that never masks speech, and with recorded cross-platform rights.

Keep one theme object or token file per Reel for color, type, spacing, easing and motion presets. The theme must implement that Reel's visual direction; never inherit the last Reel's palette, card layout or decoration. Use real fonts and text layers for every essential word. Keep the topic subject and mechanism visually dominant over background effects.

## Deterministic production loop

Use the current duration brief and the implementation checks in FAST-WORKFLOW.md. Prefer bounded local-frame shot components over a giant generated multiscene response. Validate installed fonts/imports, strictly ascending clamped interpolation ranges, seconds/frame units and the actual Sequence/Freeze clock behavior. Check that a closed gate really blocks a proposed action and only opens after approval. Render from immutable revision inputs; recheck the actual final output after repairs or concatenation. No progress dots, scene counters, repeated ILLUSTRATIVE stamps or purely decorative perpetual motion.

1. Create a motion map in the storyboard: beat name, narration time, visible state, entrance, hold, change, exit and safe-area risk.
2. Render the opening, densest state and longest subtitle as a pilot with final fonts and export settings.
3. Inspect exact stills for the hook, each mechanism state, payoff and risky transitions. Include motion extrema, not only settled frames.
4. Repair clipping, unreadable type, awkward easing, simultaneous competing motion, stale frames, missing exits and timing drift.
5. Render the complete master, watch it at normal speed with audio, and inspect phone-size evidence for every scene/text state.
6. Re-render after repairs and bind evidence to the final source and master hashes.

Do not deliver a preview, source project or successful command as proof of a finished Reel. Delivery requires the actual master, complete decode, measured properties, inspected frames, full playback review and the separate platform checks defined by the workflow.

## External skill references

When installed and relevant, use these skills for implementation detail while this guide controls reel-specific routing and QA:

- `remotion-motion-graphics` for Remotion motion patterns, captions, sound and frame inspection.
- `gsap-core`, `gsap-timeline`, `gsap-performance` and related GSAP skills for timeline and SVG/DOM choreography.
- `threejs-fundamentals`, `threejs-animation`, `threejs-lighting`, `threejs-postprocessing` and `threejs-performance` for purposeful 3D scenes.

Do not copy another repository's demo visual treatment into the channel. Adapt techniques to the approved visual direction and retain source/license records for external assets.
