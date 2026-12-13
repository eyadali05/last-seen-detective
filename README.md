# LAST SEEN — Stages 1–6

**Map-first crisis command center / synthetic hackathon exercise**

Complete cumulative repository. No earlier ZIP is required. The frontend has moved to `frontend/src/` and the original API endpoints, database models, evidence chain and venue portal are retained. All fixtures, cameras, organizations, and sightings are fictional. This is not a real-world missing-child tracking tool, identity verification system, or legal request system. Only byte-identical generated PNGs are accepted. Keep both servers on loopback; no real surveillance, external dispatch, or personal data.

## 1. Exact installation

Prerequisites: Python 3.11 or 3.12, Node.js 20.9+ (22 LTS recommended), VS Code, and internet access for initial dependency installation. No GPU or AI model download is necessary for the default demonstration.

Extract the ZIP into a new directory; open the extracted `last-seen` folder. Windows PowerShell terminal 1 (repository root):

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Terminal 2 (repository root):

```powershell
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:3000. API: http://127.0.0.1:8000/docs; health: http://127.0.0.1:8000/api/health. Keep both terminals running. The backend creates 55 cameras, 24 POIs, four synthetic CCTV frames, and an offline street grid. Use a single Uvicorn worker (WebSocket fanout is in-process).

Linux/macOS backend equivalent:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Frontend commands are identical. Optional models: `requirements-ai.txt` and `requirements-agents.txt`. Set `LAST_SEEN_YOLO_WEIGHTS` / `LAST_SEEN_CLIP_WEIGHTS` to existing local checkpoints; enable EasyOCR with `LAST_SEEN_EASYOCR=1` after preparing its weights. CPU fallback uses the illustration ROIs, GrabCut, HOG and silhouette. No model auto-download is needed. Optional OSMnx/Open-Meteo and CARTO tiles are disabled by default; the synthetic grid is deterministic and offline.

## 2. Three-minute judge demonstration (new Stage 5–6 UI)

| Clock | What to do | What to defend |
|---|---|---|
| 0:00–0:30 | Click **Load Live Hackathon Demo Scenario** in the intake modal or Demo in the anchor pill. It creates a fresh case at scripted 16:45 MYT, age 7–9, daylight fixture with stripped metadata, manual pin and time uncertainty. | Missing GPS/time are genuine fixture properties. The facilitator supplied exercise time; no false solar inference. |
| 0:30–1:00 | Collapse the side drawers, inspect the network probability contours and ranked camera list. Drag the time horizon; it is a read-only preview until Apply horizon. | Conditional pedestrian network mass, not Euclidean circles. Familiar places, age, modeled coverage, uncertainty. |
| 1:00–1:35 | Click **Advance Demo Step**. At scripted 17:20, a transit camera yields a dusk-exposure candidate. In Matches, inspect color disabled and structural score; **Confirm sighting**. | Human verification, clock windows, network pace, heading and hypothetical transit branches. Dusk exposure at this clock is scripted, not astronomical dusk. |
| 1:35–2:15 | Click **Advance Demo Step** again. At 19:30, the scenario uses explicit scripted rain/night overrides. Outreach tab opens; approve the highlighted request. Open Venue Portal (Demo), click **Use staged Night IR fixture**, then **Submit Footage to Responders**. Return to command tab. | Approval is durable; no external message was sent. Upload token expires, is single-use, and accepts only original fixtures. Rain is simulated, not an Open-Meteo observation. |
| 2:15–2:45 | Open Matches. Review IR similarity bars and four ranked alternatives, color weight zero. Confirm the IR candidate only after reviewing it. Click a timeline event to pan to its known location. Verify SHA-256. | Alternatives are unverified, not declared false positives. With optional attributes absent, structure takes all the weight; no fabricated OpenCLIP values. |
| 2:45–3:00 | Click the info icon for **System Assumptions & Engineering Trade-Offs**; export responder briefing via the download icon. | Transparent failure modes, independent chain anchoring limitation, privacy, reproducibility. |

The staged scan is deterministic and explicitly uses a fictional dusk archive rather than depending on randomly ranked camera fixture lighting. The actual parallel Tier-1 scanner remains available in Matches. The default IR image has one target illustration and four distractor illustrations (rather than exactly three); all five are scored, the top ROI is surfaced, and the other scores remain visible. Real-world accuracy cannot be inferred. To restart the scenario, click Demo again; old cases remain in the case selector. A rejected transit candidate prevents automatic advancement; restart for the scripted sequence. The initial anchor is a facilitator-confirmed fictional observation, not a model confirmation.

### Manual exercise intake

Click **New Search**. Select a synthetic fixture or upload its exact PNG; drag a bounding box or use its known demo ROI. Analysis badges update automatically. Missing timestamp can remain blank; for a timestamp use ISO 8601 with explicit offset. Search seeded city names or enter `lat, lng`, or use the map-pin button and click the map. Add familiar-place labels at their selected coordinates, then return the pin to the last-seen location. Object and shadow lines must both be drawn and an independently calibrated metric ratio is needed for solar estimation; no inferred timestamp is applied automatically. Inspect a camera, then choose Matches to mark a reviewed interval cleared. Rejecting one crop does not clear a camera. Advanced search controls under Cameras expose explicit origin, online mode and rain/night overrides.

## 3. Architecture

```mermaid
flowchart TD
  A[Fixture upload / visual intake / manual pin] --> B[Forensics: EXIF, OCR, illumination, solar guardrail]
  B --> C[Confirmed synthetic anchor + uncertainty]
  C --> D[Network SAR / behavioral priors]
  D --> E[Camera priority / information gain]
  E --> F[Tier 1 bounded fixture scanner]
  E --> G[Tier 2 durable approval queue]
  E --> H[Tier 3 exercise preservation PDF]
  G --> I[Coordinator approval]
  I --> J[Single-use synthetic venue portal]
  F --> K[Dual-stream appearance scoring]
  J --> K
  K --> L[Human review]
  L -->|Confirm| D
  L -->|Reject| M[Audit assertion]
  D --> M
  H --> M
  J --> M
  M --> N[(SQLite SHA-256 evidence chain)]
  N --> O[WebSocket / animated map HUD]
  N --> P[Verified responder briefing PDF]
  D --> Q[Read-only horizon preview]
  Q --> O
```

- `backend/demo_data/scenario_runner.py`: persisted demo phases, explicit clock and weather assumptions.
- `backend/core/stage5_api.py`: read-only preview, verified briefing PDF with schematic committed map and camera coordinates.
- `backend/vision/`: illumination, metadata, OCR, optional model paths, synthetic-only scoring and bounded parallel scans.
- `backend/geo/`: cached/synthetic pedestrian graph, motion and negative-evidence pruning, weather/shelter assumptions.
- `backend/agents/`: approval workflow, optional LangGraph, preservation drafts.
- `frontend/src/components/IntakeModal.tsx`, `CommandMap.tsx`, `FloatingHUD.tsx`, `AssumptionsModal.tsx`: floating full-viewport shell, animations and interaction.
- `frontend/src/app/page.tsx`: state orchestration, reconnecting WebSocket, read-only debounced scrubber, launch and demo controls.
- `frontend/src/app/venue-upload/[token]/page.tsx`: standalone upload portal.
- `STAGES_1_4_REFERENCE.md`: historical implementation notes, optional model setup and API contracts. Its old dashboard navigation and paths are superseded by this README.

Stage 5 additions: `POST /api/demo/scenario`, `GET /api/demo/scenario/{case_id}`, `POST /api/demo/scenario/{case_id}/advance`, `POST /api/cases/{id}/search/preview`, `GET /api/cases/{id}/briefing-pdf`. Existing Stage 1–4 API paths are retained.

## 4. Defensible engineering and failure modes

- Unknown time and EXIF absence are first-class; metadata and OCR are unverified clues. The solar estimator cannot infer metric shadows from uncalibrated image lines. Lighting classification is a heuristic; monochrome does not prove IR. Scripted dusk is an exposure regime, not a claim about Kuala Lumpur sunset at 17:20.
- Age speeds and probability contours are illustrative ISRID-inspired engineering priors, not empirical ISRID quantiles. The network is finite. Route lines connect sightings and hypothetical transit stops, not reconstructed actual paths. Camera ranking is modeled coverage entropy, not measured coverage.
- OSMnx is optional; it loads cached graph when available and falls back to synthetic graph on exception. The optional upstream service may take longer than its per-request timeout because of library retry behavior. Open-Meteo exceptions fall back to labelled dry assumptions and calculated solar context, not invented observed temperatures. Demo is independent of network access. Horizon preview uses offline graph for responsiveness; if the committed run used OSM, preview may differ. Export always uses the committed run, not scrubber preview.
- Low-quality fixture diagnostics use image size and Laplacian variance. Real/arbitrary image uploads are rejected rather than attempting to identify a person. An empty scan makes one bounded retry (+15 minutes uncertainty, +4 cameras); if still empty the UI recommends reviewing availability and expanding coordinator-approved outreach. Unknown capture time stays unknown. The mock archive is generated relative to the scenario; this is not validation on historical CCTV.
- Optional attributes are unavailable until local OpenCLIP weights are configured. Candidate scores are uncalibrated similarity, not identity probabilities. No automatic candidate confirmation. The SHA-256 chain is local and detects inconsistent edits, not complete privileged rewrites or truncation without an external checkpoint.
- No real CCTV, private infrastructure access, real venue dispatch, face recognition, or actual rescue decision support. Preservation/briefing documents are watermarked synthetic exercise drafts. Production would require validated models, calibrated coverage, authentication, data governance, separately verified authority, independent chain anchoring and more extensive operational validation.
- Framer Motion spring transitions, staggered marker CSS animations, sequential contour opacity transitions and dashed schematic route vectors are implemented. These are fades of recalculated polygon geometry, not continuous polygon vertex morphing. The dark CARTO raster is opt-in; offline grid is the default. The PDF uses a schematic vector map rather than a browser screenshot. The responsive HUD is collapsible, not yet browser-tested.

## 5. Verification & local troubleshooting

From repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run typecheck
npm run build
```

Cumulative backend tests: **12 passed** in the authoring environment, covering original tests plus full scripted demo, manual approval, IR upload, briefing PDF, read-only horizon, empty scan bounded retry and weather timeout fallback. The demo's CPU fixture scores were about 0.994 dusk and 0.954 IR, with zero IR color weight; these are synthetic examples only. PDF generated and rendered. All 10 TypeScript/TSX source files passed syntax parsing; npm dependency resolution failed with `EAI_AGAIN` in the authoring environment, so full type checking, Next.js compilation and browser animation testing are unverified. Optional model weights and live APIs are untested. This is a runnable-source hackathon prototype, not production-ready software.

If port 3000 or 8000 is in use, stop the previous version. If install fails, verify Node/npm registry connectivity; the app cannot run until dependencies install. If the map cannot initialize WebGL, coordinate fields and ranked lists remain available; try browser hardware acceleration. Keep backend reachable at `NEXT_PUBLIC_API_URL` (default `http://127.0.0.1:8000`); see `frontend/.env.example`. For a clean new demo, leave prior runtime folders separate. To preserve prior local exercise data, set `LAST_SEEN_DATA_DIR` to its directory before starting backend. Existing evidence-referenced fixtures are never overwritten. No real data should be used.

## 6. First-run troubleshooting on Windows

- Run `py -3.11 --version`, `node --version`, and `npm --version` before installing. If PowerShell blocks npm.ps1, run `npm.cmd install` and `npm.cmd run dev` instead (no policy change needed).
- If `requirements.txt` is not found, use `Get-Location` and `Get-ChildItem` to verify you are in the extracted project root.
- If npm reports EAI_AGAIN / ENOTFOUND, try `npm.cmd ping` and `Resolve-DnsName registry.npmjs.org`; use a working network before retrying. Offline demo means offline after dependencies have been installed.
- If the UI cannot reach the backend, open http://127.0.0.1:8000/api/health first. Expected mode is `SYNTHETIC_ONLY`. Restart the frontend after any environment variable change.
- To run tests without changing the live case database, open a third terminal at the project root and run ` .\.venv\Scripts\python.exe -m pytest -q`. The suite uses a temporary directory.
- To stop the servers, press Ctrl+C in each terminal. Restart using the same launch commands; no reinstall is required unless dependencies change.

## 7. Latest verification

On 13 December 2026 the full backend suite was rerun: 12/12 passed. A separate end-to-end API exercise generated the actual briefing PDF, verified the chain, and returned an IR fixture similarity of 0.9544 with color weight 0, attribute weight 0 (model unavailable), and structure weight 1. The scripted shelter mixture was 0.85. These are synthetic software test outputs, not field accuracy. Frontend dependency resolution remained blocked by DNS; dashboard screenshots and full browser verification are not yet available.
