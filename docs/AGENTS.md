# AI agent architecture

The roles are prompt/contract responsibilities. The detached Python controller dispatches typed actions to a configured local FreeLLM router; installing Codex, Claude or a particular chat UI is not required by the controller. A role is not automatically a separate spawned agent.

```mermaid
flowchart TD
  A["Operator brief and bounded planning"] --> B["Scout and fact checker collect primary evidence"]
  B --> C["Independent discovery approval"]
  C --> D["Explainer, scriptwriter and art director develop the reel"]
  D --> E["Independent script review and voice rights preflight"]
  E --> F["Voice, timed captions and editable scenes"]
  F --> G["Independent media, cover and copy review"]
  G --> H["Local review assets"]
  H -->|Explicit authorization| I["Publisher and platform reviewer"]
  I --> J["Production archive and final receipt"]
```

| Role | Responsibility | Handoff |
| --- | --- | --- |
| 00 Head producer | Plan typed steps, track budgets, checkpoints and blockers | Job state and action ledger |
| 01 Topic scout | Compare distinct fresh stories against prior output | Discovery receipts and brief |
| 02 Research fact checker | Retrieve primary evidence and original event timestamps | Sources and claim provenance |
| 03 Technical explainer | Convert mechanisms into accessible causal examples | Explanation for script |
| 04 Hook scriptwriter | Write an accurate hook, early value and payoff | Canonical narration and script |
| 05 Visual/thumbnail designer | Design mobile-readable visuals and crop-safe covers | Art and cover concepts |
| 06 Voice producer | Generate configured ElevenLabs voice after script gate; reuse matching audio | Audio and voice receipt |
| 07 Caption packager | Align metadata and public copy with the delivered promise | Platform titles/captions |
| 08 Video editor | Implement storyboard, motion and timed captions | Editable source and master |
| 09 Final QA reviewer | Independently inspect facts, text, layout, audio/video and crops | Hash-bound release evidence |
| 10 Audience analyst | Evaluate actual results supplied by the operator | Suggestions for future briefs |
| 11 Story art director | Select distinct topic-specific visual treatments | Visual direction and storyboard |

Stage prompts live in `agent-prompts/`. The shared policy supplies required inputs, named story checks, thresholds and delivery files. `context.py` assembles stage context; `transport.py` routes and records actual provider/model usage; `store.py` signs private receipts. `operations.py` permits bounded actions and runs generated code in Bubblewrap. Creator routes are excluded from independent review. Changed artifacts invalidate affected evidence.

A production job checkpoints on unavailable providers or failed hard gates. Quota retries and bounded repairs do not establish approval. Status, uploads accepted, processing complete and observed platform playback are separate outcomes. Historical fixtures do not establish production quality.
