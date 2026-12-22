<div align="center">

# ResumeX

**Evidence-backed resume intelligence, personalized career roadmaps, and a tool-calling AI Copilot — built around Lovely Professional University (LPU) campus placement drives and latest hiring trends.**

[![Release](https://img.shields.io/badge/release-v2.0.0-4f46e5.svg)](CHANGELOG.md)
[![Live Demo](https://img.shields.io/badge/live%20demo-resume--x--henna.vercel.app-111827.svg)](https://resume-x-henna.vercel.app)
[![Deployed on Vercel](https://img.shields.io/badge/Vercel-Serverless%20%2B%20Vite-000000.svg?logo=vercel)](https://resume-x-henna.vercel.app)
[![Python](https://img.shields.io/badge/python-3.10.11-3776ab.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.162.0-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-19.3.1-61dafb.svg)](https://react.dev/)
[![Vite](https://img.shields.io/badge/Vite-8.3.5-646cff.svg)](https://vite.dev/)
[![Tests](https://img.shields.io/badge/tests-450%20passing-047857.svg)](#testing--verification)

**Live App:** [https://resume-x-henna.vercel.app](https://resume-x-henna.vercel.app)

</div>

---

## About the Project (LPU Campus Placement Focus)

**ResumeX** was built specifically around **Lovely Professional University (LPU) campus placement drives** and the latest hiring trends observed across the **2025–2027 LPU placement cycle**. Rather than relying on generic black-box "ATS scores" or hallucinated LLM numbers, ResumeX combines **deterministic Python scoring** with **scoped LLM reasoning** so students can see *exactly* what evidence their resume demonstrates, what skills campus recruiters repeatedly ask for, and what to build next.

In its local authorized placement workspace, ResumeX analyzes **757 deduplicated campus placement notices across 564 unique companies** (deadlines spanning **May 2025 – January 2027**). Those campus demand patterns shaped the platform's **17 career-role scorecards (92 weighted criteria)**:

- **Software & Web Engineering:** Full-Stack Developer, Backend Developer, Frontend Developer, QA & Software Test Engineer, Cloud / DevOps Engineer
- **Data & Business:** Data Analyst / BI Analyst, Data Engineer, Data Scientist, Sales & Business Development Associate
- **AI / ML Specialties (8 tracks):** Applied AI, Generative AI / LLM & RAG, AI Agent Engineer, NLP, Speech & Voice AI, Computer Vision, Machine Learning, and MLOps

> **Privacy Note:** No raw university HTML notices, personal resumes, API keys, or SQLite review databases are included in this public repository. Instead, a compact, PII-sanitized snapshot (`app/data/campus_placement_snapshot.json.gz` — `182.3 KB`, **757 drives / 564 companies / 368 roles / 4 reviewed benchmarks / 5 preparation guides**, scrubbed of emails, phone numbers, URLs, drive codes, and `.htm` paths) is bundled so public clones and the live Vercel deployment work 100% out of the box across every tab and feature.

---

## Key Features

- **Evidence-Backed Resume Analysis (100% Local)** — Upload a PDF or DOCX resume (up to 10 MB) and score it locally against 17 career roles with zero API calls. Every criterion is classified as **Demonstrated** (`1.0×` weight), **Mentioned only** (`0.5×` weight), or **Not found in resume** (`0×` — *never* labeled as "candidate lacks skill").
- **ResumeX Career Copilot (Bounded Tool-Calling AI Agent)** — Slide-over chat assistant powered by **7 read-only deterministic Python tools** (`list_career_roles`, `compare_all_roles`, `inspect_role_evidence`, `simulate_score_upgrade`, `get_study_and_project_plan`, `generate_interview_prep_context`, and `query_campus_placements`). Includes:
  - Bounded Groq tool-calling loop (`MAX_AGENT_STEPS = 4`, `MAX_TOOL_CALLS = 6`)
  - Automatic PII redaction (names, emails, phones including `+CC XXXXX XXXXX`, URLs) & prompt-injection boundaries
  - **100% offline "Local tools" toggle** (zero LLM calls, identical deterministic tools)
  - XSS-safe Markdown table rendering, collapsible **Tools used** execution traces, desktop expand toggle, and mobile full-screen sheet
- **Dual Career Roadmaps, Adaptive Checks & PDF Export** — Switch between the gap-first **Normal Roadmap** and the editable **Detailed Personalized Roadmap** (1–40 h/week, up to 16 weeks with explicit overflow reporting), complete with project-reuse recommendations, diagnostic skill checks, completion checklists, and browser-generated `pdfmake` PDF exports. Personalizing study preferences never mutates the resume score.
- **Custom Job Description Analysis** — Paste any role title and JD. Groq extracts structured requirements once (`JobD`) and resume facts (`Resume`), Python computes the deterministic match score, and gap-validated advice falls back to deterministic rules if the LLM is unavailable.
- **LPU Campus Placement Package & Role Explorer** — Works out of the box via the bundled PII-sanitized LPU snapshot (or live local HTML notices). Filter **757 campus drives across 564 unique companies** by preset LPA chips (`5+`, `8+`, `10+`, `15+`, `20+ LPA`), custom minimum LPA, **Role filter** (`SDE`, `Data Analyst`, `AI/ML`, `Backend`, etc.), **Company search** (including 10 Indian recruiter acronym groups: `TCS`, `CTS`, `PwC`, `EY`, `L&T`, `HCL`, `JPMC`, `GS`, `MMT`, `IBM`), and **Highest / Lowest CTC sort**, plus browse **368 campus job titles** across the top 10 role families. Guards against fixed/variable breakups and monthly `lacs per month` stipends, deduplicates re-saved notices semantically, and reports both unique companies and total drives.

---

## Architecture

```mermaid
flowchart LR
    UI["React 19 + Vite UI<br/>(Workspaces + CopilotDrawer)"] -->|HTTP / Multipart| API["FastAPI v2.0.0<br/>(Uvicorn / Vercel Serverless)"]
    API --> Extract["In-Memory PDF / DOCX Parser<br/>(pypdf / python-docx)"]
    Extract --> Core["Deterministic Python Engines<br/>(profile_matching · candidate_profile · capability_reasoning)"]
    Core --> UI
    API --> Agent["Bounded Career Copilot Agent<br/>(app/copilot_agent.py · max 4 steps)"]
    Agent <--> Tools["7 Read-Only Deterministic Tools<br/>(app/copilot_tools.py · PII-redacted)"]
    Agent <--> Groq["Groq API<br/>(openai/gpt-oss-120b)"]
    Agent -->|Local mode / fallback| Tools
    Tools --> Stats["LPU Placement Stats Engine<br/>(app/placement_stats.py · Local HTML + Sanitized Snapshot)"]
    Extract --> Groq
    API --> Review["Optional Local Placement Catalogue<br/>& SQLite Approval Ledger"]
```

Read more in [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md), [docs/architecture.md](docs/architecture.md), and [docs/copilot-agent-architecture.md](docs/copilot-agent-architecture.md).

---

## Version Details & Tech Stack

**Release:** `ResumeX v2.0.0` (2026-12-22) · See [CHANGELOG.md](CHANGELOG.md)

| Layer | Component | Verified Version |
|---|---|---|
| **Runtime (Backend)** | Python | `3.10.11` (`3.10+` supported) |
| **Web API** | FastAPI | `0.162.0` |
| **ASGI Server** | Uvicorn | `0.54.0` |
| **Validation** | Pydantic | `2.14.2` |
| **PDF Parsing** | pypdf | `6.21.4` |
| **DOCX Parsing** | python-docx | `1.2.0` |
| **LLM SDK & Model** | groq (`openai/gpt-oss-120b`, `temperature=0`) | `1.7.0` |
| **HTTP / Env / Multipart** | httpx / python-dotenv / python-multipart | `0.28.1` / `1.2.4` / `0.0.32` |
| **Local Review Ledger** | SQLite3 (stdlib, `PRAGMA user_version = 2`) | Built-in |
| **Runtime (Frontend)** | Node.js / npm | `24.14.0` / `11.9.0` |
| **UI Framework** | React / React DOM | `19.3.1` |
| **Build Tool** | Vite | `8.3.5` |
| **Styling** | Tailwind CSS / `@tailwindcss/vite` | `4.3.3` |
| **Icons** | lucide-react | `1.65.0` |
| **PDF Export** | pdfmake | `0.2.23` |
| **Cloud Deployment** | Vercel (Vite Static SPA + Python Serverless Function via `api/index.py` & `vercel.json`) | Production (`resume-x-henna.vercel.app`) |

### AI Agent Tech Stack (ResumeX Copilot)

ResumeX Copilot is built as a **custom, zero-framework tool-calling agent** (no LangChain or LangGraph dependency overhead), giving full control over determinism, step budgets, privacy, and testability:

| Agent Layer | Stack & Implementation |
|---|---|
| **LLM & Function Calling** | **Groq Python SDK (`1.7.0`)** with instant 0s-delay failover (`openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `qwen/qwen3.8-27b`, `temperature=0`) & compacted tool payloads |
| **Agent Loop & Budgets** | Custom bounded Python orchestration loop (`app/copilot_agent.py`) enforcing `MAX_AGENT_STEPS = 4`, `MAX_TOOL_CALLS = 6`, malformed-JSON recovery, and final step-budget synthesis |
| **Safety & Privacy** | Regex PII redaction (`redact_pii`: name, email, phone incl. `+CC XXXXX XXXXX`, URLs), history sanitization, and untrusted-data prompt-injection boundaries |
| **Offline Deterministic Fallback** | Pure-Python intent router calling the exact same 7 tools with zero LLM requests when **Local tools** mode is selected or Groq is unavailable |
| **Tool Layer (7 Read-Only Tools)** | **Python `3.10`** · **Pydantic `2.14.2`** (`CandidateProfile`, `EvidenceValidator`) · **pypdf `6.21.4`** & **python-docx `1.2.0`** (`SourceBlock` provenance) · **`functools.lru_cache`** placement analytics |
| **Stateless API Transport** | **FastAPI `0.162.0`** · **Uvicorn `0.54.0`** · **`python-multipart 0.0.32`** (`POST /api/copilot/chat` via `run_in_threadpool`, zero stored chat/upload history) |
| **Agent UI & Rendering** | **React `19.3.1`** · **Vite `8.3.5`** · **Tailwind CSS `4.3.3`** · **`lucide-react 1.65.0`** · custom XSS-safe Markdown table parser (`parseMessageBlocks`), `AbortController`, and collapsible **Tools used** traces |
| **Agent Testing** | Python **`unittest`** · FastAPI **`TestClient` (`httpx 0.28.1`)** · multi-turn **`ScriptedGroqClient`** mock harness · Node **`node --test`** |

---

## Complete Installation & Run Guide

### Prerequisites

- **Git**
- **Python 3.10+** (`python3.10` or Windows `py -3.10`)
- **Node.js 20+** (tested on **Node.js 24.14.0** with npm **11.9.0**)
- *(Optional)* A free **Groq API key** (`GROQ_API_KEY`) — only needed for **Custom JD**, **reviewed placement scoring**, and **Copilot "AI Agent" mode**. All 17 career roles, roadmaps, PDF exports, and Copilot **"Local tools"** mode run 100% locally without an API key.

### 1. Clone the Repository

```sh
git clone https://github.com/Karan7856/ResumeX.git
cd ResumeX
```

### 2. Install Backend Dependencies

**Windows (PowerShell):**
```powershell
py -3.10 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

**macOS / Linux:**
```sh
python3.10 -m venv venv
./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt
```

### 3. Install Frontend Dependencies

**Windows (PowerShell):**
```powershell
npm.cmd --prefix frontend ci
```

**macOS / Linux:**
```sh
npm --prefix frontend ci
```

### 4. Configure Environment Variables (Optional)

Copy `.env.example` to `.env` in the repository root and set `GROQ_API_KEY` if you want LLM-powered features:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```sh
cp .env.example .env
```

### 5. Start the Backend Server (Port `8022`)

From the repository root, run:

**Windows (PowerShell):**
```powershell
$env:RESUMEX_CONTEXTUAL_ROADMAP = '1'
$env:RESUMEX_CONTEXTUAL_SHADOW = '0'
$env:RESUMEX_CONTEXTUAL_REMOTE = '0'
$env:RESUMEX_HYBRID_ROADMAP = '0'
$env:RESUMEX_REVIEW_MODE = '0'
.\venv\Scripts\python.exe -m uvicorn app.api:app --app-dir . --host 127.0.0.1 --port 8022 --no-proxy-headers --reload --reload-dir app
```

**macOS / Linux:**
```sh
RESUMEX_CONTEXTUAL_ROADMAP=1 RESUMEX_CONTEXTUAL_SHADOW=0 RESUMEX_CONTEXTUAL_REMOTE=0 RESUMEX_HYBRID_ROADMAP=0 RESUMEX_REVIEW_MODE=0 \
  ./venv/bin/python -m uvicorn app.api:app --app-dir . --host 127.0.0.1 --port 8022 --no-proxy-headers --reload --reload-dir app
```

### 6. Start the Frontend Server (Port `5173`)

Open a **second terminal** in the repository root:

**Windows (PowerShell):**
```powershell
$env:VITE_RESUMEX_DUAL_ROADMAP = '1'
$env:VITE_RESUMEX_HYBRID_ROADMAP = '0'
npm.cmd --prefix frontend run dev -- --strictPort
```

**macOS / Linux:**
```sh
VITE_RESUMEX_DUAL_ROADMAP=1 VITE_RESUMEX_HYBRID_ROADMAP=0 \
  npm --prefix frontend run dev -- --strictPort
```

### 7. Open & Verify

- **Web App:** http://127.0.0.1:5173
- **API Health Check:** http://127.0.0.1:8022/api/health → `{"status":"ok"}`
- **Interactive Swagger Docs:** http://127.0.0.1:8022/docs

> Frontend dev mode defaults to `http://127.0.0.1:8022`; production builds default to same-origin `/api/...`. Override at startup or build time via `VITE_API_URL`. Backend CORS always permits `http://localhost:5173` and `http://127.0.0.1:5173`, plus any comma-separated origins in `ALLOWED_ORIGINS`.

---

## Deploy to Vercel

**Live production deployment:** [https://resume-x-henna.vercel.app](https://resume-x-henna.vercel.app) *(full multi-tool Groq **AI Agent** mode, **Custom JD**, **17 Career Roles**, and **564-company / 757-drive Placement Insights** active)*

ResumeX ships with an all-in-one Vercel configuration (`vercel.json` + `api/index.py` + `.vercelignore`) that builds the React/Vite frontend into `frontend/dist` and runs the FastAPI backend as a Python serverless function under the same origin (zero CORS setup needed, `maxDuration: 60` with Fluid Compute).

1. Go to [vercel.com/new](https://vercel.com/new) and click **Import** next to **`Karan7856/ResumeX`** *(use **Import** rather than Clone so pushes to `main` auto-deploy without creating a duplicate repo)*.
2. Keep **Root Directory** as `./` and change **Application Preset** from `Services` to **`Other`** — `vercel.json` handles the frontend build (`frontend/dist`) and routes `/api/*` to `api/index.py`.
3. Under **Settings → Environment Variables**, add `GROQ_API_KEY` (and click **Redeploy** if added after the initial build) to enable Custom JD analysis and Copilot **AI Agent** mode.

> **Campus dataset & upload limit on Vercel:** A compact, PII-sanitized snapshot of the LPU campus placement dataset (**757 drives / 564 companies / 368 roles / 4 reviewed benchmarks / 5 preparation guides**, `182.3 KB`) is bundled at `app/data/campus_placement_snapshot.json.gz` so **Placement insights**, **Placement evidence and reading**, **Reviewed placement checks**, and **Copilot placement queries** all work live on Vercel while raw HTML notices remain private/gitignored. Refresh it locally anytime with `python scripts/export_campus_snapshot.py`. Note that Vercel serverless functions cap request bodies at **4.5 MB** (vs. **10 MB** locally or in Docker).

---

## API Reference

| Method & Route | Purpose |
|---|---|
| `GET /api/health` | Health check returning `{"status": "ok"}` |
| `GET /api/placement/skill-profiles` | List all 17 career roles, weighted criteria, and roadmaps |
| `POST /api/placement/skill-profiles/{profile_id}/analyze` | Score a PDF/DOCX resume locally for a career role and return contextual roadmap data |
| `POST /api/copilot/chat` | Stateless Career Copilot agent (`message`, optional `resume`, `active_role_id`, `history`, `custom_jd_summary`, `use_llm`) |
| `POST /api/analyze` | Custom JD analysis (`resume`, `role`, `job_description`) via single-pass Groq extraction + deterministic scoring |
| `GET /api/placement/stats` | Query campus placement package/role statistics (`min_lpa`, `max_lpa`, `strict_above`, `role`, `company`, `min_stipend`, `sort_by`, `limit`); reads local notices or falls back to bundled sanitized snapshot |
| `GET /api/placement/discovered-roles` | Browse job titles, top 10 role families, and companies from local HTML notices or bundled sanitized snapshot |
| `GET /api/placement/target-roles` | Eligible target categories, reviewed checklists, and coverage |
| `POST /api/placement/target-roles/{target_id}/analyze` | Score resume against a reviewed target-role checklist (`resume`, `checklist_version`) |
| `GET /api/placement/roles` | Browse reviewed placement families and postings |
| `GET /api/placement/reviewed-roles` | List postings eligible for reviewed scoring |
| `GET /api/placement/roles/{role_id}` | Evidence, readiness, and current checklist version |
| `POST /api/placement/roles/{role_id}/analyze` | Score resume against a specific reviewed posting (`resume`, `checklist_version`) |

### Quick `curl` Examples

```sh
# Health check
curl http://127.0.0.1:8022/api/health

# Career Copilot (100% local, zero API key required)
curl -F "message=What skills carry the most weight for Backend Developer?" \
  -F "use_llm=false" \
  http://127.0.0.1:8022/api/copilot/chat

# Custom JD analysis (requires GROQ_API_KEY)
curl -F "resume=@sample.pdf" -F "role=Data Engineer" \
  -F "job_description=Build data pipelines. SQL and Python are required." \
  http://127.0.0.1:8022/api/analyze
```

*(On Windows PowerShell, use `curl.exe` on a single line.)*

Uploads accept text-based **PDF** and **DOCX** up to **10 MB**, validated by extension, MIME type, and magic bytes (`%PDF-` / `PK\x03\x04`). Common status codes: `409` outdated checklist, `413` too large, `415` unsupported/spoofed file, `422` invalid input or empty/scanned PDF, `502` upstream extraction failure, `503` unconfigured key or missing local placement catalogue.

---

## Private LPU Placement Data Setup (Optional)

A public clone (and the live Vercel deployment) works **100% out of the box** — including **Package & Role Explorer** (`/api/placement/stats`), **Browse Placement Roles** (`/api/placement/discovered-roles`), **Placement evidence and reading** (`/api/placement/skill-profiles`), **Reviewed placement checks & preparation guides** (`/api/placement/target-roles`), and **Copilot placement queries** — using the bundled PII-sanitized snapshot at `app/data/campus_placement_snapshot.json.gz`.

Only local human-review administration (`#placement-review`) or regenerating `app/data/campus_placement_snapshot.json.gz` after downloading new campus HTML notices (`python scripts/export_campus_snapshot.py`) requires placing these gitignored custodian assets locally:

| Local Path | Purpose |
|---|---|
| `outputs/placement_level1_catalogue/catalogue.jsonl` | Pinned notice inventory |
| `outputs/placement_intelligence/phase-f/build-manifest.json` | Publication identity and SHA-256 digests |
| `outputs/placement_intelligence/phase-f/role-families.json` | Role families |
| `outputs/placement_intelligence/phase-f/role-family-membership.json` | Posting membership |
| `outputs/placement_intelligence/phase-f/company-skill-evidence.json` | Evidence and citations |
| `job_descriptions/portal_2027/` | Pinned original HTML notices for quote & hash verification |
| `job_descriptions/portal_extra/` | Optional additional downloaded HTML notices (auto-merged & semantically deduplicated by `app/placement_stats.py`) |
| `outputs/placement_review/approval-ledger-v1.sqlite3` | Local human approval ledger |

For local reviewer administration details, see [docs/placement-evidence-review.md](docs/placement-evidence-review.md).

---

## Testing & Verification

Run from the repository root (use `.\venv\Scripts\python.exe` and `npm.cmd` on Windows):

```sh
# Backend full unit & integration suite (408 tests, zero live LLM calls)
./venv/bin/python -B -m unittest discover -s tests

# Frontend unit tests (42 tests)
npm --prefix frontend test

# Production build
npm --prefix frontend run build
```

Verified on `v2.0.0` (2026-12-23):
- **408 / 408** backend tests passing (including Vercel serverless entrypoint, `ALLOWED_ORIGINS` CORS parsing, snapshot fallback loaders, multi-model Copilot failover + payload compaction, non-finite `NaN`/`Inf` rejection, and automated PII-scrubbing audit verifying 0 emails, 0 URLs, 0 `.htm` paths, and 0 Indian 10-digit phone numbers in `campus_placement_snapshot.json.gz`)
- **42 / 42** frontend unit tests passing (**450** automated tests total)
- **Vite production build** passing (`dist/`, verified zero hardcoded localhost URLs in production bundle)
- **113 / 113** 17-role PDF/DOCX parity, upload fuzzing, prompt-injection, PII redaction, and CORS checks passing
- Live desktop (`1440×900`), mobile (`390×844`), and Vercel production (`https://resume-x-henna.vercel.app`) E2E checks passing — including live multi-tool Groq **AI Agent** mode — with **0 console errors**

---

## Project Structure

```text
ResumeX/
├── api/
│   └── index.py                      # Vercel serverless entrypoint for FastAPI
├── app/
│   ├── data/
│   │   └── campus_placement_snapshot.json.gz # PII-sanitized LPU snapshot for cloud deploys
│   ├── api.py                        # FastAPI routes, upload validation, CORS
│   ├── profile_matching.py           # 17-role rubrics (92 criteria) & deterministic scorer
│   ├── resume_source.py              # PDF/DOCX ordered SourceBlock & project-boundary parser
│   ├── candidate_profile.py          # Versioned CandidateProfile & EvidenceValidator
│   ├── capability_reasoning.py       # Within-entry capability proofs
│   ├── contextual_personalization.py # Contextual roadmap learning projection
│   ├── copilot_tools.py              # 7 read-only, PII-redacting Copilot tools & schemas
│   ├── copilot_agent.py              # Bounded Groq tool-calling loop & offline fallback
│   ├── placement_stats.py            # LPA/stipend parser, role/company lookup & LRU cache
│   ├── placement_scoring.py          # Approved checklist builder & version hashing
│   ├── placement_review_store.py     # SQLite approval ledger with atomic os.link backup
│   └── analysis.py / scoring.py      # Custom JD orchestration & deterministic scorer
├── frontend/
│   ├── src/App.jsx                   # Topbar, tab persistence, workspace shell
│   ├── src/PlacementPicker.jsx       # 17-role selector & reviewed placement checks
│   ├── src/MatchWorkspace.jsx        # Scorecard, evidence view & role roadmap
│   ├── src/PreparationPlanner.jsx    # Normal & Detailed roadmaps, PDF export
│   ├── src/PlacementRoleBrowser.jsx  # Package & role explorer + campus notice browser
│   ├── src/CopilotDrawer.jsx         # Slide-over Career Copilot agent UI
│   ├── src/copilot.js                # Safe Markdown table parser & FormData helpers
│   └── src/style.css                 # Responsive design system
├── docs/                             # Architecture, API, Copilot agent & placement docs
├── scripts/
│   ├── export_campus_snapshot.py     # PII-scrubbing exporter for LPU placement snapshot
│   └── container_smoke.py            # Non-root offline Docker smoke test
├── tests/                            # 408 backend tests & synthetic fixtures
├── ARCHITECTURE_DECISIONS.md         # Core design ADRs (ADR-01 to ADR-06)
├── CHANGELOG.md                      # Release history
├── Dockerfile                        # Hardened non-root Python backend container
├── THIRD-PARTY-NOTICES.md            # Dependency license notices
├── .env.example                      # Safe environment variable template
├── .vercelignore                     # Lean serverless bundle exclusions
├── vercel.json                       # All-in-one Vercel config (Vite + FastAPI)
└── requirements.txt                  # Pinned Python dependencies
```

---

## Privacy, Security & Limitations

- **Stateless uploads:** Web upload routes process PDF/DOCX files in memory and store no upload history.
- **PII redaction:** Before calling Groq for Custom JD advice or Copilot AI Agent mode, contact PII (detected header name, email, phone, URLs, personal-field lines) is redacted.
- **Local vs. remote processing:** With the recommended run commands above, **17-role scoring**, **contextual roadmaps**, **Package & Role Explorer**, and **Copilot Local tools** never call external LLM APIs.
- **Limitations:** Scanned image-only PDFs require an embedded text layer. Match scores reflect *evidence documented inside the uploaded file*. Validation on a larger fresh, independently labeled unseen real-CV cohort remains planned as future work.

---

## Troubleshooting

- **Frontend cannot reach backend:** Confirm `http://127.0.0.1:8022/api/health` responds `{"status":"ok"}`. Restart Vite after changing `VITE_API_URL`.
- **Port `8022` or `5173` already in use:** Stop the existing process occupying the port before restarting.
- **Copilot says `Local fallback`:** Either `GROQ_API_KEY` is not set (locally in `.env` or on Vercel under **Settings → Environment Variables → Redeploy**), the quota is exhausted, or Groq was unreachable. Deterministic local tools still answer accurately.
- **Refreshing campus placement data:** Drop new HTML notices into `job_descriptions/portal_extra/` and run `python scripts/export_campus_snapshot.py` to rebuild `app/data/campus_placement_snapshot.json.gz`.

---

## License & Third-Party Notices

ResumeX currently has no declared open-source license. Third-party dependencies retain their own licenses — see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). The backend also ships with a hardened non-root [Dockerfile](Dockerfile) and full endpoint contract in [docs/API.md](docs/API.md). University placement notices and human review decisions remain private and require separate authorization.

## Author

**Karan Raj** · Lovely Professional University · [GitHub](https://github.com/Karan7856) · [Live App](https://resume-x-henna.vercel.app)
