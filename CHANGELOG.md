# Changelog

All notable changes to **ResumeX** are documented here.

## v2.0.0 — 2026-12-22 (Updated 2026-12-23 for Vercel Production)

Major release introducing the bounded **ResumeX Career Copilot Agent**, **LPU Campus Placement Package & Role Explorer**, PII-sanitized cloud placement snapshot, contextual evidence reasoning, dual roadmaps, all-in-one Vercel deployment (`https://resume-x-henna.vercel.app`), and a complete responsive UI redesign.

### Added
- **All-in-One Vercel Cloud Deployment & Sanitized LPU Snapshot** (`api/index.py`, `vercel.json`, `.vercelignore`, `scripts/export_campus_snapshot.py`, `app/data/campus_placement_snapshot.json.gz`):
  - Same-origin Vite static SPA + Python FastAPI serverless function deployment (`maxDuration: 60`) with configurable `ALLOWED_ORIGINS` CORS support.
  - Compact `182.3 KB` PII-sanitized snapshot (**757 drives / 564 unique companies / 368 discovered roles / 4 reviewed benchmarks / 5 preparation guides**) enabling 100% of placement features in cloud/public deployments while keeping raw university HTML notices private/gitignored.
- **ResumeX Career Copilot Agent** (`app/copilot_tools.py`, `app/copilot_agent.py`, `POST /api/copilot/chat`, `frontend/src/CopilotDrawer.jsx`):
  - 7 deterministic, read-only tools: `list_career_roles`, `compare_all_roles`, `inspect_role_evidence`, `simulate_score_upgrade`, `get_study_and_project_plan`, `generate_interview_prep_context`, and `query_campus_placements`.
  - Bounded Groq tool-calling loop (`MAX_AGENT_STEPS = 4`, `MAX_TOOL_CALLS = 6`) with PII redaction (`redact_pii`), prompt-injection boundaries, history sanitization, and automatic 100% offline **Local tools** deterministic fallback.
  - Slide-over drawer with safe XSS-free Markdown table rendering (`parseMessageBlocks`), collapsible **Tools used** execution traces, desktop expand toggle (`472px` → `680px`), `Escape` close, and full-screen responsive mobile layout (`390×844`).
- **LPU Campus Placement Package & Role Explorer** (`app/placement_stats.py`, `GET /api/placement/stats`, `frontend/src/PlacementRoleBrowser.jsx`):
  - Deterministic LPA & monthly stipend parser guarding against fixed/variable breakups, `includes`/`inclusive of` allowances, non-CTC bonus/reward lines, and monthly `lacs per month` stipends.
  - Company acronym/alias matching (`TCS`, `CTS`, `PwC`, `EY`, `L&T`, `HCL`, `JPMC`, `GS`, `MMT`, `IBM`), honest coverage notes when notices are absent, semantic deduplication across re-saved portal HTMLs, and LRU-cached auto-merging of `job_descriptions/portal_extra/`.
  - `sort_by="lowest" | "highest"` with verified `lowest_offers` and `highest_offers` computed across all matched records.
- **Contextual Candidate Profile & Capability Reasoning** (`app/resume_source.py`, `app/candidate_profile.py`, `app/competency_requirements.py`, `app/capability_reasoning.py`, `app/contextual_personalization.py`, `app/full_stack_preparation.py`, `app/normal_roadmap_evidence.py`).
- **Dual Career Roadmaps & Adaptive Skill Checks** (`frontend/src/PreparationPlanner.jsx`, `frontend/src/LearningPreferenceForm.jsx`, `frontend/src/AdaptiveSkillCheck.jsx`):
  - Gap-first **Normal Roadmap** and editable **Detailed Personalized Roadmap** (up to 16 weeks with explicit overflow tracking) and `pdfmake` PDF export.
- **Complete UI/UX Redesign** (`frontend/index.html`, `frontend/src/style.css`):
  - Plus Jakarta Sans + Inter + JetBrains Mono typography, sticky frosted-glass topbar, midnight-indigo score hero with animated SVG ring, dot-pattern dropzone, bento KPI tiles, and tab-switch state persistence.
- **Documentation & Tests**:
  - Added `ARCHITECTURE_DECISIONS.md`, `docs/copilot-agent-architecture.md`, `tests/test_copilot_agent.py`, `tests/test_placement_stats.py`, and `frontend/src/copilot.test.js`.

### Changed
- Aligned backend FastAPI version (`app/api.py`) and frontend package version (`frontend/package.json`) to `2.0.0`.
- Upgraded `.gitignore` to keep local session notes, personal study handbooks, and internal evaluation CSVs/reports out of the public repository.
- Fixed LRU cache thrashing in `app/placement_stats.py` (`maxsize=512` → `4096` + merged signature cache), reducing warm placement query latency from `~2.55s` to `~135ms` across 757 deduplicated notices.

### Verified
- **408 / 408** backend `unittest` tests passing (including Vercel entrypoint, CORS parsing, snapshot fallback loaders, multi-model Copilot failover, `NaN`/`Inf` input hardening, and PII-scrubbing audit).
- **42 / 42** frontend `node --test` tests passing (**450** automated tests total).
- **Vite production build** passing cleanly (`dist/`, zero hardcoded localhost URLs).
- **113 / 113** 17-role PDF/DOCX parity, upload fuzzing, prompt-injection, PII redaction, and CORS checks passing.
- Live desktop (`1440×900`), mobile (`390×844`), and Vercel production (`https://resume-x-henna.vercel.app`) E2E verification passing with **0 console errors** and **100% HTTP 200** across all public routes.

---

## v1.0.0

Initial portable public release of ResumeX:
- 17 built-in career roles (92 weighted criteria) with deterministic local scoring (`applied` = 1.0×, `listed` = 0.5×, `missing` = 0).
- Custom JD workflow with single-pass Groq requirement extraction, deterministic matching, and fallback advice.
- Pinned university placement catalogue reader and localhost-gated SQLite human review ledger.
- React + Vite frontend with FastAPI stateless upload validation (PDF & DOCX up to 10 MB).
