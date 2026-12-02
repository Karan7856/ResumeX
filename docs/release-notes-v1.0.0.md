## Overview

ResumeX V1 helps students and early-career applicants compare a PDF or DOCX résumé with a target career role. It explains the evidence behind each criterion, identifies skill gaps and turns the results into a preparation plan. Match scores describe evidence against a role rubric. They do not predict hiring outcomes.

## Career roles

The public edition supports **17 career roles** with **92 weighted scoring criteria** in total.

| Area | Roles |
| --- | --- |
| Software engineering | Full-Stack Developer, Backend Developer, Frontend Developer, QA & Software Test Engineer, Cloud / DevOps Engineer |
| Data | Data Scientist, Data Analyst / BI Analyst, Data Engineer |
| AI and machine learning | Applied AI Engineer, Generative AI / LLM & RAG Engineer, AI Agent Engineer, NLP Engineer, Speech & Voice AI Engineer, Computer Vision Engineer, Machine Learning Engineer, MLOps Engineer |
| Business | Sales & Business Development Associate |

## What’s included

- **Evidence-backed résumé assessment** for text-based PDF and DOCX files up to 10 MB. Inspect demonstrated strengths, skill mentions and missing evidence.
- **Custom JD analysis** for a pasted job description. This workflow requires a Groq API key configured on the backend.
- **Normal Roadmap** based on résumé evidence and target-role requirements.
- **Detailed Personalized Roadmap** with student-selected learning preferences, independent of the numerical résumé score.
- **Weekly scheduling** with adjustable study hours, progress checklists, project recommendations and workload disclosure beyond the 16-week schedule.
- **PDF exports** for both roadmap modes, generated in the browser.

## Technology and installation

The backend uses Python 3.10, FastAPI, Uvicorn, pypdf and python-docx. The frontend uses React, Vite, Tailwind CSS and pdfmake.

Clone the public repository or download GitHub’s generated source archive. The [README](https://github.com/Karan7856/ResumeX/blob/v1.0.0/README.md) provides Windows, macOS and Linux setup commands. The manual setup runs FastAPI on port `8022` and Vite on port `5173`. Use `RESUMEX_CONTEXTUAL_ROADMAP=1` for backend contextual evidence and `VITE_RESUMEX_DUAL_ROADMAP=1` to enable both roadmap modes. See the [API reference](https://github.com/Karan7856/ResumeX/blob/v1.0.0/docs/API.md) for endpoints and request examples.

The source also includes a Dockerfile for the Linux AMD64 FastAPI backend. The [container instructions](https://github.com/Karan7856/ResumeX/blob/v1.0.0/README.md#containerized-backend) cover local builds. This source-only release does not publish a GHCR image.

## Verification

The verified public source baseline passed **330 backend tests** with **15 skips** for excluded private inputs or optional fixtures, and **37 frontend tests**. The production frontend build passed with a bundle-size warning for PDF dependencies. Synthetic PDF and DOCX uploads, both roadmap modes, both PDF exports and mocked Custom JD were exercised in the public baseline. The verification made no live Groq requests.

## Known limitations and public edition

- Independent validation on fresh real résumés is pending. Résumé phrasing and layout can affect evidence recognition, and preparation hours are estimates.
- Scanned PDFs require a text layer. Public V1 is documented for local use.
- Generic role analysis and roadmap exports work without a Groq key. Custom JD uses Groq and is subject to provider availability.
- University placement notices, reviewed employer scoring, reviewer tools and private data are excluded. Screenshots use synthetic examples.
- GitHub supplies the source ZIP and tarball. The release has no compiled frontend attachments. ResumeX has no declared open-source license. See the [third-party notices](https://github.com/Karan7856/ResumeX/blob/v1.0.0/THIRD-PARTY-NOTICES.md).
