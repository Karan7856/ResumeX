# ResumeX Architecture (v2.0.0)

## Runtime Flow (Web Application)

```mermaid
flowchart TD
    UI["React 19 + Vite UI<br/>(Résumé analysis · Custom JD · Placement insights · Copilot)"] --> API["FastAPI v2.0.0 (app/api.py)"]
    API --> V["Validate upload: extension, MIME, magic bytes, <=10 MB"]
    V --> E["Extract PDF/DOCX text & SourceBlocks in memory"]

    E --> L["17-Role Local Scoring (app/profile_matching.py)"]
    L --> C["Contextual Profile & Reasoning<br/>(candidate_profile · capability_reasoning · contextual_personalization)"]
    C --> UI

    E --> JD["Custom JD Pipeline (app/analysis.py)"]
    JD --> G1["Groq: extract requirements once + résumé JSON"]
    G1 --> S["Deterministic scoring (app/scoring.py)"]
    S --> A["Groq advice (validated) or fallback_advice()"]
    A --> UI

    API --> AG["Career Copilot Agent (app/copilot_agent.py)"]
    AG <--> T["7 Read-Only Deterministic Tools (app/copilot_tools.py)"]
    AG <--> G2["Groq tool-calling (max 4 steps, PII-redacted)"]
    AG -->|Local mode / outage| FB["Deterministic local intent fallback"]
    T --> PS["LPU Placement Stats (app/placement_stats.py · LRU-cached)"]
    AG --> UI
```

Uploads keep no session or upload history. Optional reviewed placement analysis reads a pinned catalogue and local SQLite approval ledger (see [README.md](../README.md)).

## Key Modules

| Module | Responsibility |
|---|---|
| `app/api.py` | FastAPI app (`v2.0.0`), CORS, upload validation, threadpool dispatch, safe error handling |
| `app/profile_matching.py` | 17 career-role scorecards (92 weighted criteria), section/clause scoping, evidence classification |
| `app/resume_source.py` | Ordered PDF/DOCX `SourceBlock` extraction, section tracking, project `entry_anchor` boundaries |
| `app/candidate_profile.py` | Versioned `CandidateProfile` (`candidate-profile/v1`) and `EvidenceValidator` |
| `app/competency_requirements.py` | Declarative operation/artifact/context competency rules |
| `app/capability_reasoning.py` | Within-entry `CapabilityProof` composition (direct/transferable, RAG pipeline, stack links) |
| `app/contextual_personalization.py` | Optional contextual roadmap projection (keeps résumé scores invariant) |
| `app/copilot_tools.py` | 7 read-only, PII-redacting deterministic tools, JSON schemas, and safe dispatcher |
| `app/copilot_agent.py` | Bounded Groq tool-calling loop (`MAX_AGENT_STEPS = 4`, `MAX_TOOL_CALLS = 6`) + local fallback |
| `app/placement_stats.py` | Deterministic LPA/stipend parser, role/company aliases, semantic deduplication, LRU-cached folder merge |
| `app/placement_scoring.py` & `app/placement_review_store.py` | Approved checklist construction, version hashing, and SQLite approval ledger (`os.link` atomic restore) |
| `app/analysis.py` & `app/scoring.py` | Custom JD orchestration, single requirement extraction, deterministic matching, fallback advice |
| `app/resume_parser.py` | Groq extraction prompts (`JobD`/`Resume`), PDF/DOCX readers, and CLI |
| `app/skill_normalizer.py`, `app/skill_aliases.json` | Canonical skill normalization and explicit alias map |
| `frontend/src/App.jsx` | Shell, frosted-glass topbar, tab-switch state persistence |
| `frontend/src/PlacementPicker.jsx` & `MatchWorkspace.jsx` | 17-role workspace, score hero, criteria breakdown, reviewed checks |
| `frontend/src/PreparationPlanner.jsx` | Normal & Detailed Personalized roadmaps, completion tracker, `pdfmake` export |
| `frontend/src/PlacementRoleBrowser.jsx` | Interactive LPU Package & Role Explorer + campus notice browser |
| `frontend/src/CopilotDrawer.jsx` & `copilot.js` | Slide-over Career Copilot UI, XSS-safe Markdown table parser, tool traces |

## Architectural Boundaries

See [ARCHITECTURE_DECISIONS.md](../ARCHITECTURE_DECISIONS.md) for the complete ADR log:
- **ADR-01:** Deterministic Python scoring — the LLM never sets or modifies scores.
- **ADR-02:** Evidence provenance & epistemic humility (`"not found in résumé"`, never `"lacks skill"`).
- **ADR-03:** Role-independent `CandidateProfile` boundary.
- **ADR-04:** Scoped LLM usage, PII redaction, prompt-injection boundaries, and fallback safety.
- **ADR-05:** Strict separation between résumé scoring and roadmap personalization.
- **ADR-06:** Stateless web uploads, localhost-fenced SQLite approval ledger, and atomic backup restore.
