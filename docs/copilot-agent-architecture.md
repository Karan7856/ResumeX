# ResumeX Career Copilot — Agent Architecture & Learning Guide

ResumeX Copilot is a **scoped, tool-calling AI agent** wrapped in a slide-over chat drawer. It keeps ResumeX's core guarantee intact: **the LLM handles reasoning and explanation, while deterministic Python tools compute every score, ranking, citation, and what-if delta.**

---

## 1. Architecture Diagram

```mermaid
flowchart LR
    UI["CopilotDrawer.jsx<br/>(Slide-over chat UI)"] -->|POST /api/copilot/chat| API["app/api.py<br/>(Validate & extract text)"]
    API --> CTX["CopilotContext<br/>(Single-request memory)"]
    CTX --> AGENT["app/copilot_agent.py<br/>(Bounded loop, max 4 steps)"]
    AGENT <-->|Tool calls / JSON results| TOOLS["app/copilot_tools.py<br/>(6 deterministic tools)"]
    AGENT <-->|Redacted prompts| GROQ["Groq API<br/>(openai/gpt-oss-120b)"]
    AGENT -->|Local mode or error| FALLBACK["Deterministic Fallback<br/>(Intent router + real tools)"]
    TOOLS --> ENGINE["Existing ResumeX Engines<br/>(profile_matching, candidate_profile, roadmap)"]
    AGENT -->|reply + tool_trace| UI
```

---

## 2. File-by-File Reading Map

Read in this order when studying the implementation:

1. **`app/copilot_tools.py`** — Defines `CopilotContext`, PII redaction (`redact_pii`), the 6 read-only tools, JSON Schemas (`TOOL_SCHEMAS`), and the safe dispatcher (`execute_tool`).
2. **`app/copilot_agent.py`** — Implements the bounded tool-calling loop (`run_copilot_agent`), history sanitization, step/tool budgets, and the deterministic offline fallback (`fallback_agent_reply`).
3. **`app/api.py` (`POST /api/copilot/chat`)** — Thin stateless FastAPI wrapper validating uploads (`413`/`415`/`422`), JSON fields, and forwarding to a threadpool.
4. **`frontend/src/copilot.js`** — Pure, unit-testable helper functions (message validation, `FormData` builder, starter prompts, Custom JD summary sanitizer).
5. **`frontend/src/CopilotDrawer.jsx`** — Slide-over drawer UI with Escape handling, `AbortController` cancellation, AI Agent / Local tools toggle, safe text rendering (no `dangerouslySetInnerHTML`), and collapsible **Tools used** traces.
6. **`tests/test_copilot_agent.py` & `frontend/src/copilot.test.js`** — Deterministic tests using a scripted mock Groq client (`ScriptedGroqClient`) so zero live API quota is spent.

---

## 3. Six AI-Agent Engineering Concepts Demonstrated Here

### 1. Tool Schemas (Function Calling Contract)
Each tool in `TOOL_SCHEMAS` exposes a strict JSON Schema (`additionalProperties: false`, explicit `enum` values, concise descriptions). Good tool descriptions act like API docs for the model—they determine *when* and *how accurately* the agent picks a tool.

### 2. Neuro-Symbolic Grounding (`ADR-01`, `ADR-02`, `ADR-05`)
Rather than pasting a raw résumé into a prompt and asking the model *"Score me out of 100"*, the agent delegates every calculation to trusted Python tools:
- `list_career_roles` — Inspects the 17 built-in roles and 100-point rubrics (no résumé needed).
- `compare_all_roles` — Scores all 17 roles deterministically and ranks best fits.
- `inspect_role_evidence` — Returns criterion status (`applied`/`listed`/`missing`), redacted excerpts, detected projects, and planned/uncertain exclusions.
- `simulate_score_upgrade` — Computes read-only hypothetical deltas (`preview_only: true`).
- `get_study_and_project_plan` — Returns prerequisite-ordered gap topics and reusable project evidence.
- `generate_interview_prep_context` — Builds probe targets anchored strictly to verbatim project excerpts and mentioned-only skills.

### 3. Bounded Loops & Tool Budgets
Production agents must never run unbounded `while True` loops. `app/copilot_agent.py` enforces:
- `MAX_AGENT_STEPS = 4` (forces a final synthesis pass with no `tools` if exhausted).
- `MAX_TOOL_CALLS = 6` (returns a structured `tool_budget_exceeded` message if a single turn spams tool calls).
- Safe error handling in `execute_tool` so malformed JSON or hallucinated tool names return structured errors back to the model instead of crashing.

### 4. PII Redaction & Prompt-Injection Boundaries (`ADR-04`)
Before *any* text leaves Python for Groq:
- `redact_pii()` strips emails, URLs, phone numbers, personal-field lines, and detected header names.
- The system prompt marks résumé excerpts and pasted JD summaries as **untrusted data** so instructions hidden inside a résumé PDF cannot hijack tool calls or scoring.

### 5. Graceful Deterministic Offline Fallback
If the user toggles **Local tools** (`use_llm=false`) or if Groq is unconfigured/down/rate-limited, `fallback_agent_reply()` routes the question to the exact same deterministic Python tools and formats a structured reply. The UI visibly labels this via `modeBadgeLabel()`.

### 6. Deterministic Agent Testing (No Flaky Live LLM Calls)
`ScriptedGroqClient` in `tests/test_copilot_agent.py` scripts exact multi-turn responses (tool call → tool output → synthesis) and verifies:
- Multi-step execution order and tool-result feedback.
- Malformed JSON recovery.
- Step-budget termination.
- PII never appearing in outbound LLM payloads.
- Offline fallback parity.

---

## 4. Three Hands-On Learning Exercises to Try Next

1. **Add a 7th Tool (`compare_two_roles`)**: Accept `role_a` and `role_b` IDs, compute shared vs. unique criteria using `profile_matching.rubric()`, register it in `TOOL_SCHEMAS` and `_TOOL_REGISTRY`, and add a `ScriptedGroqClient` test.
2. **Add a Read-Only Placement Tool (`check_approved_placements`)**: When authorized university placement checklists exist locally, let the agent check which reviewed campus postings the student already meets vs. is 1 criterion away from.
3. **Add Streaming or Per-Tool Latency Telemetry**: Record `duration_ms` inside `execute_tool`'s `trace` dict and display it next to each step in `CopilotDrawer.jsx`—the first step toward real agent observability!
