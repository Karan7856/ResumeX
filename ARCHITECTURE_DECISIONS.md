# ResumeX — Architecture Decisions

## ADR-01: Deterministic Python Scoring (The LLM Never Sets Scores)
- **Decision:** All numeric match percentages, weighted criterion points, and credit totals are computed exclusively by deterministic Python functions (`app/profile_matching.py`, `app/scoring.py`, `app/analysis.py`, `app/placement_scoring.py`). Language models are forbidden from emitting or modifying scores.
- **Reasoning & Tradeoffs:**
  - Guarantees reproducible arithmetic, exact per-criterion auditability, and unit-testable edge cases.
  - Prevents numeric hallucination and prompt-injected score inflation.
  - *Tradeoff:* Deterministic rules are conservative and can under-credit novel phrasing until generalizable patterns are validated; in Custom JD mode, upstream LLM extraction errors can still indirectly affect inputs to the deterministic calculator.

---

## ADR-02: Evidence Provenance, Validation & Epistemic Humility
- **Decision:**
  1. Missing résumé text is always classified as `"not found in résumé"` / `"unknown"`, never as proof that the candidate lacks the skill.
  2. Contextual claims must resolve to request-local `SourceBlock` IDs (`b1..bN`) and verbatim normalized excerpts verified by `EvidenceValidator` (`app/candidate_profile.py`).
  3. Action verbs are scoped to clauses, sections, and entry boundaries, explicitly filtering skills inventories, negations, future/modal claims (`would`, `could`, `might`, `planned`), tutorial reproductions, and third-party work (*"instructor built"*).
- **Reasoning & Tradeoffs:**
  - Eliminates fabricated citations and cross-project capability leakage (such as combining vector search from Project A with LLM calls from Project B into a false RAG pipeline proof).
  - *Tradeoff:* Strict container/anchor checks drop associations when layout headings lack recognized boundary cues (addressed incrementally in V2 Enhancements 1.1 and 1.2).

---

## ADR-03: Role-Independent `CandidateProfile` Boundary (`candidate-profile/v1`)
- **Decision:** Separate résumé fact extraction (`SourceBlock` -> `CandidateProfile` via the `CandidateExtractor` protocol in `app/candidate_profile.py`) from role-specific capability proofs (`app/capability_reasoning.py`) and curriculum mapping (`app/contextual_personalization.py`).
- **Reasoning & Tradeoffs:**
  - Keeps extraction role-agnostic: one validated `CandidateProfile` can be projected onto any of the 17 career roles without re-parsing or biasing extraction toward a target rubric.
  - Enables a pluggable `CandidateExtractor` boundary so the default local extractor (`extract_candidate_locally`) and the opt-in shadow Groq extractor (`GroqCandidateExtractor`) must pass the exact same `EvidenceValidator` contract.

---

## ADR-04: Scoped LLM Responsibilities, Fallbacks & Provider Stability
- **Decision:**
  - Keep the 17 built-in career role analyses and contextual roadmaps **100% local and zero-API-call** in standard operation.
  - Use **Groq** (`openai/gpt-oss-120b`, `temperature=0`, JSON object mode) only for unstructured Custom JD extraction/advice and reviewed placement résumé extraction (plus explicitly opt-in shadow/hybrid pilots disabled by default).
  - Never automatically replace Groq with Gemini or another provider simply because a different AI assistant is used for coding.
- **Safeguards:**
  - Extract job requirements **once** per Custom JD request so scoring, gaps, and advice share identical denominators.
  - Strip candidate contact PII before advice prompts or shadow extraction (`app/analysis.py`, `app/contextual_extractor.py`), treat résumé text as untrusted data against prompt injection, discard LLM advice for skills outside computed `gaps`, and fall back to deterministic `fallback_advice()` if advice generation fails.

---

## ADR-05: Strict Separation Between Résumé Scoring and Roadmap Personalization
- **Decision:** Résumé scoring (`score`, `criteria`) and preparation planning (`learning`, Normal Roadmap, Detailed Personalized Roadmap, Adaptive Skill Checks, weekly study hours) operate as independent layers.
- **Reasoning & Tradeoffs:**
  - A résumé score measures **documented evidence currently visible in the file**, whereas a roadmap schedules **what the student should practice next**.
  - Allowing self-reported preferences, diagnostic quiz retries, or weekly hour changes to mutate the résumé score would destroy scorecard integrity; conversely, deriving study hours via `100 - score` would ignore prerequisite dependencies and topic granularity.
  - If contextual roadmap generation raises any exception, `app/api.py` logs only the exception class name and returns the complete legacy response intact.

---

## ADR-06: Stateless Uploads, SQLite Approval Ledger & Atomic Backup Publication
- **Decision:**
  - **Stateless Web Uploads:** PDF/DOCX uploads are processed in memory per request (`BytesIO`) with no upload history table or session persistence.
  - **Local SQLite Reviewer Ledger:** Human review decisions for university placement postings are stored in `outputs/placement_review/approval-ledger-v1.sqlite3` using `PRAGMA user_version = 2`, `BEGIN IMMEDIATE` write transactions, append-only revision rows, optimistic concurrency (`expected_revision`), and SHA-256 verification against pinned HTML notices and Phase F manifests (`app/placement_review_store.py`). Read paths open SQLite in read-only URI mode (`?mode=ro`).
  - **Atomic Exclusive Restore via `os.link`:** `restore_backup()` builds and verifies the SQLite ledger in a temporary staging directory, then publishes it to the target path via `os.link(staged, target)` so an existing ledger can never be silently overwritten.
  - **Sandbox Invariant:** Restricted Windows sandboxes may block `os.link` (`WinError 5`), but `restore_backup()` passes in normal Windows execution and **must not** be weakened to a non-atomic copy/overwrite to accommodate sandbox limitations.
  - **Privacy & Localhost Fencing:** Private placement catalogues, HTML notices, `.env` keys, candidate résumés, and SQLite ledgers are gitignored and excluded from commits/logs. Reviewer API endpoints return `404` unless explicitly enabled on loopback with no proxy forwarding headers and constant-time bearer token verification (`secrets.compare_digest`).
