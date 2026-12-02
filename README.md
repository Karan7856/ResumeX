# ResumeX V1

**Turn résumé evidence into a role-specific preparation plan.**

ResumeX helps students and early-career applicants see how their résumé aligns with a target role, understand which competencies need stronger evidence, and build a weekly study plan. It combines **17 career roles**, **92 weighted scoring criteria**, and two downloadable roadmap modes.

[![Latest GitHub release](https://img.shields.io/github/v/release/Karan7856/ResumeX)](https://github.com/Karan7856/ResumeX/releases/latest) ![Python 3.10](https://img.shields.io/badge/Python-3.10-3776AB) ![FastAPI](https://img.shields.io/badge/API-FastAPI-009688) ![React](https://img.shields.io/badge/UI-React-087EA4) ![Vite](https://img.shields.io/badge/Build-Vite-646CFF)

[Features](#features) · [Career roles](#career-roles) · [Architecture](#architecture) · [Setup](#local-installation) · [Docker](#containerized-backend) · [User guide](#user-guide) · [API reference](docs/API.md) · [Tests](#tests-and-verification)

![ResumeX career-role analysis showing a Full-Stack Developer match score and roadmap controls](docs/screenshots/resume-analysis.png)

*Actual interface with a synthetic résumé. The score illustrates the workflow.*

## About ResumeX

A résumé checker that returns a single score leaves the user guessing which details support it and what to practice next. ResumeX shows the evidence behind each role-specific criterion, distinguishes demonstrated work from a skill mention, and uses competency-level findings to guide preparation. A match score describes alignment with the selected role using evidence in the submitted résumé. It does not estimate the chance of being hired.

## Features

| Feature | What you can do |
| --- | --- |
| Résumé upload | Upload or drag in a text-based PDF or DOCX up to 10 MB. ResumeX extracts readable text from the document. |
| Role analysis | Search 17 career profiles. Inspect weighted criteria, supporting résumé excerpts, and missing evidence. |
| Skill-gap assessment | See how demonstrated, related, mentioned, or unverified competencies affect the learning plan. |
| Custom JD | Paste a role and job description to see a match breakdown, gaps, and improvement priorities. This workflow requires Groq. |
| Career roadmaps | Start with the Normal Roadmap or set learning preferences in the Detailed Personalized Roadmap. Both organize work into stages and can reuse a relevant existing project. |
| Scheduling and progress | Set weekly study hours, expand weekly activities, and check off planned topics. Plans schedule up to 16 weeks and disclose remaining work. Checklist changes track progress within the current analysis. |
| PDF and responsive interface | Export either roadmap from its own download button. Use the workspace on desktop or mobile. |

The public edition supports generic role analysis, roadmap planning, and Custom JD. Its placement view has no university notices. Reviewed employer scoring and reviewer tools are disabled in this edition.

## Career roles

Changing the role changes the rubric, required competencies, and practice recommendations. The same experience can support different criteria depending on the target role.

| Area | Roles |
| --- | --- |
| Software engineering | Full-Stack Developer, Backend Developer, Frontend Developer, QA & Software Test Engineer, Cloud / DevOps Engineer |
| Data | Data Scientist, Data Analyst / BI Analyst, Data Engineer |
| AI and machine learning | Applied AI Engineer, Generative AI / LLM & RAG Engineer, AI Agent Engineer, NLP Engineer, Speech & Voice AI Engineer, Computer Vision Engineer, Machine Learning Engineer, MLOps Engineer |
| Business | Sales & Business Development Associate |

## Architecture

```mermaid
flowchart LR
    User[User] --> UI[React workspace]
    UI --> Role[Select career role]
    Role --> API[FastAPI upload and validation]
    UI -->|Custom JD and upload| API
    API --> Extract[Extract PDF or DOCX text]
    subgraph Local[Local career-role analysis]
      Rules[Role criteria and contextual evidence]
      Rules --> Score[Deterministic scoring]
      Rules --> Assess[Competency assessment]
    end
    Extract -->|Career role| Rules
    Score --> Results[Match and evidence]
    Assess --> Plan[Normal or Detailed Roadmap in React]
    Plan --> Schedule[Weekly schedule and workload]
    Schedule --> PDF[Browser PDF export]
    Extract -->|Custom JD only| Groq[External Groq structured extraction]
    Groq --> Custom[Deterministic Custom JD scoring and advice response]
    Custom --> UI
```

The backend validates the upload and returns the evidence and competency data. React builds both roadmap versions, calculates the weekly schedule, and generates the export locally in the browser. The public edition’s documented configuration enables local contextual analysis and keeps experimental remote and hybrid paths off.

### Technology stack

| Technology | Purpose | Where it is used |
| --- | --- | --- |
| Python | Backend and deterministic assessment logic | API handlers, evidence rules, scoring, document parsing |
| JavaScript and JSX | UI and preparation planning | React views, competency actions, weekly allocation |
| React and React DOM | Interactive workspace | Role picker, evidence, roadmap preferences, checklist |
| FastAPI and Uvicorn | HTTP API and local server | Upload routes, health endpoint, interactive API docs |
| pypdf and python-docx | PDF and DOCX text extraction | Uploaded résumés |
| Pydantic and python-multipart | Validation and multipart parsing | API inputs and structured extraction |
| Groq SDK and python-dotenv | Hosted extraction and configuration | Optional Custom JD workflow and backend key loading |
| ResumeX evidence rules and weighted rubrics | Explainable matching and practice recommendations | Role criteria and contextual competency assessment |
| pdfmake and its bundled fonts | PDF composition | Browser-side roadmap export |
| Tailwind CSS, project CSS, and Lucide React | Styles and icons | Responsive layout and interaction states |
| Vite, Vite React plugin, and Tailwind Vite plugin | Development and production builds | Frontend build pipeline |
| Node.js, npm, and Git | Development tools | Dependency installation, scripts, source control |
| unittest, HTTPX, and Node test runner | Automated verification | Backend and frontend tests, with mocked provider calls. HTTPX also supports SDK transport. |
| SQLite | Private-edition review storage | Public résumé analysis and roadmaps require no database. Reviewer storage is disabled in the public API. |

React, FastAPI, pypdf, python-docx, Groq, and pdfmake are direct dependencies. Major validators, build tools, and supporting libraries are listed by their use above. Exact installs are defined in [requirements.txt](requirements.txt) and [the npm lockfile](frontend/package-lock.json).

## Containerized backend

Build the Linux AMD64 backend locally from this source. ResumeX v1.0.0 is a source-only release. No GHCR image is available. See [GitHub Releases](https://github.com/Karan7856/ResumeX/releases).

```sh
docker build --platform linux/amd64 -t resumex-backend:local .
docker run --rm -p 127.0.0.1:8022:8022 resumex-backend:local
```

Check [backend health](http://127.0.0.1:8022/api/health). Keep the existing frontend setup to build the UI and export roadmaps in the browser.

The image enables local contextual analysis and disables experimental remote extraction and hybrid analysis by default. Generic role analysis works without a provider key. To enable Custom JD, create a local file outside the image build context containing `GROQ_API_KEY=<your key>`, then pass `--env-file <path>` to `docker run` before the image name. Keep this file out of Git and share only résumés and job descriptions you are authorized to send to Groq.

From the clone, run the manual frontend install and startup commands below with `VITE_RESUMEX_DUAL_ROADMAP=1`. Vite uses `http://127.0.0.1:8022` by default. Set `VITE_API_URL` before starting Vite if you map the backend to a different host port. Open the frontend at `http://localhost:5173` or `http://127.0.0.1:5173`, the origins allowed by the local API. Keep the backend bound to loopback for local use.

## Local installation

The public setup was verified on Windows with Python **3.10.11** and Node.js **24.14.0**. The local npm and Git versions checked for this guide are **11.9.0** and **2.55.0.windows.2**. These are reference versions, not published minimums. The macOS and Linux commands are provided for equivalent setups and were not exercised in the release verification.

Check your tools with `python --version`, `node --version`, `npm --version`, and `git --version`. On Windows, run `py -3.10 --version` if you use the Python launcher. On macOS or Linux, use `python3.10 --version` if it is installed under that name.

### Windows PowerShell

Terminal 1, from the directory where you want the clone:

```powershell
git clone https://github.com/Karan7856/ResumeX.git
cd ResumeX
py -3.10 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:RESUMEX_CONTEXTUAL_ROADMAP = '1'
python -m uvicorn app.api:app --host 127.0.0.1 --port 8022
```

Terminal 2, from the repository root:

```powershell
npm.cmd --prefix frontend ci
$env:VITE_RESUMEX_DUAL_ROADMAP = '1'
npm.cmd --prefix frontend run dev -- --strictPort
```

### macOS and Linux

Terminal 1:

```sh
git clone https://github.com/Karan7856/ResumeX.git
cd ResumeX
python3.10 -m venv venv
. venv/bin/activate
python -m pip install -r requirements.txt
RESUMEX_CONTEXTUAL_ROADMAP=1 python -m uvicorn app.api:app --host 127.0.0.1 --port 8022
```

Terminal 2, from the repository root:

```sh
npm --prefix frontend ci
VITE_RESUMEX_DUAL_ROADMAP=1 npm --prefix frontend run dev -- --strictPort
```

Keep both terminals running. Open [ResumeX](http://127.0.0.1:5173) and check [backend health](http://127.0.0.1:8022/api/health).

### Configuration and external API

| Variable | Required or optional | Default | Purpose |
| --- | --- | --- | --- |
| `RESUMEX_CONTEXTUAL_ROADMAP` | Set to `1` for the documented V1 setup | Off | Enables validated local contextual evidence for roadmap planning. Set in the backend process environment. |
| `VITE_RESUMEX_DUAL_ROADMAP` | Set to `1` for both roadmap modes | Off | Enables the Detailed Personalized Roadmap interface. Set at frontend startup or build time. |
| `VITE_API_URL` | Optional | `http://127.0.0.1:8022` | Backend URL used by the frontend. |
| `GROQ_API_KEY` | Required only for Custom JD | Unset | Authenticates Groq requests from the backend. |

For Custom JD, copy [.env.example](.env.example) to `.env` in the project root, then set the key there or in the backend process environment. Create the key in GroqCloud. [Groq API keys](https://console.groq.com/keys)

```dotenv
GROQ_API_KEY=
```

**Groq** is the external API used by the documented public setup. Custom JD sends document text and job requirements for structured extraction and uses Groq for advice. The configured model is `openai/gpt-oss-120b`. If the key is missing or extraction fails, the Custom JD endpoint returns an error. If only advice generation fails, it uses deterministic advice. Generic role analysis, both roadmaps, and PDF export work without the key. The flags in the table are process variables, except that the backend also reads `GROQ_API_KEY` from the root `.env`.

### Quick start after installation

Run each command in its own terminal at the repository root.

| Service | Windows PowerShell | macOS and Linux |
| --- | --- | --- |
| Backend | Set `$env:RESUMEX_CONTEXTUAL_ROADMAP = '1'`, then run `.\venv\Scripts\python.exe -m uvicorn app.api:app --host 127.0.0.1 --port 8022` | `RESUMEX_CONTEXTUAL_ROADMAP=1 ./venv/bin/python -m uvicorn app.api:app --host 127.0.0.1 --port 8022` |
| Frontend | Set `$env:VITE_RESUMEX_DUAL_ROADMAP = '1'`, then run `npm.cmd --prefix frontend run dev -- --strictPort` | `VITE_RESUMEX_DUAL_ROADMAP=1 npm --prefix frontend run dev -- --strictPort` |

Open [the app](http://127.0.0.1:5173). [Backend health](http://127.0.0.1:8022/api/health) should return `{"status":"ok"}`. Press **Ctrl+C** in each terminal to stop the services.

## User guide

1. In **Résumé analysis**, select a career role, upload a résumé, and choose **Analyze résumé**.
2. Review the weighted match score and expand the evidence. A missing criterion means the résumé did not establish it.
3. Open the **Normal Roadmap** to see recommended learning actions, hours, and the portfolio project. Expand the weekly schedule and adjust the study commitment from the default 12 hours per week.
4. Optionally select **Detailed Personalized Roadmap**, answer the learning preferences you want to change, and generate the revised plan.
5. Mark topics complete to track progress in the current analysis. Use the PDF button for the active roadmap version.
6. To compare with a specific posting, open **Custom JD**, supply a résumé, role title and full job description, and analyze. This view provides a match and improvement advice.

| | Normal Roadmap | Detailed Personalized Roadmap |
| --- | --- | --- |
| Inputs | Résumé evidence and role requirements | Résumé evidence, role requirements, and selected learning preferences |
| Interaction | Available after analysis | Review defaults or choose **New to me**, **Need practice**, **Need revision**, or **Already know** in each stage |
| Scheduling | Adjustable weekly commitment | Adjustable weekly commitment and workload based on selected preferences |
| Output | Stages, project, schedule, checklist, and Normal PDF | Separate stages, schedule, checklist, and Detailed PDF |

<details>
<summary>View the learning roadmap interface</summary>

![Normal Roadmap with preparation hours, progress, a stage timeline, and a PDF download button](docs/screenshots/normal-roadmap.png)

</details>

## API

See the [API reference](docs/API.md) for all registered endpoints, required form fields, responses, and curl examples. With the backend running, use [Swagger UI](http://127.0.0.1:8022/docs), [ReDoc](http://127.0.0.1:8022/redoc), or the [OpenAPI schema](http://127.0.0.1:8022/openapi.json).

## Project structure

```text
ResumeX/
├── app/
│   ├── api.py                       FastAPI routes and upload validation
│   ├── analysis.py                  Résumé text extraction and Custom JD workflow
│   ├── profile_matching.py          Career-role scoring
│   └── contextual_personalization.py  Local competency evidence for planning
├── frontend/
│   ├── src/
│   │   ├── App.jsx                  Application shell and workflow navigation
│   │   ├── PreparationPlanner.jsx   Roadmap interaction and preferences
│   │   ├── preparationSchedule.js   Weekly workload allocation
│   │   └── preparationPdf.js        PDF generation
│   ├── public/                      Browser-distributed notices
│   └── package-lock.json           Exact npm dependency resolution
├── tests/                         Backend tests and synthetic fixtures
├── docs/                          API reference and screenshots
├── .env.example                   Safe backend key field
├── requirements.txt               Pinned Python dependencies
└── THIRD-PARTY-NOTICES.md           Dependency license and notice guide
```

## Tests and verification

From the project root, activate the Python environment first. Run the backend suite in a fresh terminal without the runtime roadmap override so its feature-flag tests can exercise both paths.

```sh
python -B -m unittest discover -s tests
npm --prefix frontend test
npm --prefix frontend run build
```

Use `npm.cmd` in PowerShell if script execution is restricted. To verify the same dual-roadmap build used in the documented setup, set `VITE_RESUMEX_DUAL_ROADMAP=1` before building. Generating a local build is covered by verification. Distribution of compiled assets remains pending third-party notice checks.

| Verified public snapshot | Result |
| --- | --- |
| Backend | 330 passed, 15 skipped. The skipped checks depend on excluded private inputs or optional fixtures. |
| Frontend | 37 passed |
| Production build | Passed with a bundle-size warning for the PDF dependencies |
| Workflow verification | Synthetic PDF and DOCX uploads, both generated roadmaps and PDF exports, and mocked Custom JD |

Verification used synthetic documents and mocks for provider-backed workflows. It did not exercise a live Groq request.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Python or Node is missing | Check the version commands above. On Windows, if `py -3.10` is unavailable but `python --version` shows Python 3.10, use `python -m venv venv`. Reopen the terminal after adding a tool to PATH. |
| PowerShell blocks activation | Use `.\venv\Scripts\python.exe` directly for pip and Uvicorn. Use `npm.cmd` for npm scripts. |
| Python import fails | Install `requirements.txt` with the same environment’s Python executable used to start Uvicorn. |
| Frontend install fails | Use Node 24 and run `npm --prefix frontend ci` from the root with access to the npm registry. Keep the lockfile. |
| Browser cannot reach the backend | Open [backend health](http://127.0.0.1:8022/api/health). Use the documented addresses or restart Vite after setting `VITE_API_URL`. The backend allows frontend origin `localhost:5173` or `127.0.0.1:5173` over HTTP. |
| Port already in use | Identify the process listening on `8022` or `5173` and stop it if it belongs to your earlier run. |
| Custom JD key missing, requests time out, or quota is exhausted | Check the backend key and Groq project access or quota. Retry after rate limits clear. Local role analysis remains available. |
| Résumé is rejected | Use a text-based, unprotected PDF or valid DOCX no larger than 10 MB. Scanned images require a text layer. |
| Detailed Roadmap or PDF button is missing | Run role analysis first. To enable Detailed mode, restart Vite with `VITE_RESUMEX_DUAL_ROADMAP=1`. If export fails, retry from the active roadmap and check the browser’s download settings. |

## Security, privacy, and limits

- The upload workflows process documents during the request. Multipart parsing may use temporary files. The public web app does not maintain an upload history. Roadmap preferences and checklist state live in the current browser session.
- With the documented settings, generic analysis processes résumé text locally. Custom JD sends extracted text to Groq. Only submit material you are authorized to share with that provider. Keep keys in the backend environment and out of source control.
- The matcher can miss evidence written in unfamiliar terms or layouts. Preparation hours are estimates.
- **Independent validation on fresh, previously unseen real résumés is pending.** V1 targets local use. Provider availability affects Custom JD. Private placement intelligence and reviewer workflows are unavailable in the public edition.
- The source snapshot excludes compiled frontend assets, university records, private résumés, and local credentials. Outstanding third-party notice checks apply before distributing a compiled frontend.

## ResumeX V2

Planned work includes hybrid LLM-assisted competency assessment with evidence validation, improved semantic generalization, a larger independently labeled unseen résumé evaluation, authorized RAG-based placement intelligence, deeper personalization, and production deployment and scalability.

## Author

**Karan Raj** · [GitHub](https://github.com/Karan7856)

## License

ResumeX has **no declared open-source license**. Third-party dependencies and assets retain their own license and attribution requirements. Those requirements still apply to redistributed material. See the [third-party notice guide](THIRD-PARTY-NOTICES.md).
