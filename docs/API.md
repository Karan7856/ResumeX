# ResumeX v2.0.0 API reference

The local backend runs at `http://127.0.0.1:8022`. FastAPI provides [Swagger UI](http://127.0.0.1:8022/docs), [ReDoc](http://127.0.0.1:8022/redoc), and the [OpenAPI JSON schema](http://127.0.0.1:8022/openapi.json).

## Available workflows

| Method | Path | Purpose | Required inputs | Response | External API | Public availability |
| --- | --- | --- | --- | --- | --- | --- |
| GET | `/api/health` | Check the server | None | JSON status object | No | Available |
| GET | `/api/placement/skill-profiles` | List generic career profiles, specialties, and rubrics | None | JSON with `profiles` and `files_scanned` | No | Available, with zero source notices |
| POST | `/api/placement/skill-profiles/{profile_id}/analyze` | Score a résumé and return evidence and learning data | Role ID in the path and multipart `resume` file | JSON with `profile_id`, `score`, `criteria`, `roadmap`, and `learning` | No, using the documented configuration | Available |
| POST | `/api/analyze` | Analyze a résumé against a supplied job description | Multipart `resume`, `role`, and `job_description` | JSON with the score breakdown, skill evidence, and advice | Groq | Available with a configured backend key |
| POST | `/api/copilot/chat` | Stateless bounded Career Copilot agent backed by 7 deterministic tools | Form `message`; optional `resume`, `active_role_id`, `history`, `custom_jd_summary`, `use_llm` | JSON with `reply`, `mode`, `fallback_reason`, `tool_trace`, and `steps` | Optional (`use_llm=false` runs 100% locally) | Available |

IDs such as `full-stack` come from the role catalogue. For an AI specialty, combine the parent and specialty IDs with a colon, for example `ai-ml:rag`. The role-analysis response supplies the inputs for planning. Roadmap preferences, weekly scheduling, checklist state, and PDF generation run in the frontend. They have no separate public API endpoints.

### Placement routes registered for compatibility

These routes do not access restricted data in the public edition. The response column assumes the required inputs pass FastAPI validation. A malformed submission can return `422` before an endpoint returns its availability response.

| Method | Path | Purpose | Required inputs | Response | External API in public edition | Public availability |
| --- | --- | --- | --- | --- | --- | --- |
| GET | `/api/placement/discovered-roles` | List source notices | None | JSON with empty `roles` and `top_families` and `files_scanned: 0` | No | Empty catalogue |
| GET | `/api/placement/stats` | Query campus placement package/LPA and role statistics | Optional `min_lpa`, `max_lpa`, `strict_above`, `role`, `company`, `min_stipend`, `sort_by`, `limit` | `503` JSON error when local catalogue is unavailable | No | Disabled without private catalogue |
| GET | `/api/placement/discovered-roles/{role_id}` | View a discovered title and notices | `role_id` | `404` JSON error | No | Disabled |
| GET | `/api/placement/roles` | List reviewed families and postings | None | `503` JSON error | No | Disabled |
| GET | `/api/placement/roles/{role_id}` | Inspect a placement role | `role_id` | `503` JSON error | No | Disabled |
| GET | `/api/placement/reviewed-roles` | List reviewed postings | None | `503` JSON error | No | Disabled |
| GET | `/api/placement/target-roles` | List target-role checklists | None | `503` JSON error | No | Disabled |
| POST | `/api/placement/target-roles/{target_id}/analyze` | Compare with a target-role checklist | `target_id`, multipart `resume` and `checklist_version` | `503` JSON error | No | Disabled |
| POST | `/api/placement/roles/{role_id}/analyze` | Compare with a posting checklist | `role_id`, multipart `resume` and `checklist_version` | `503` JSON error | No | Disabled |
| GET | `/api/placement/review/roles/{role_id}` | Inspect reviewer evidence | `role_id` | `404` JSON error | No | Disabled |
| POST | `/api/placement/review/roles/{role_id}/evidence/{item_id}` | Record an evidence review decision | `role_id`, `item_id`, JSON with `decision`, `reason`, and `publication_id` | `404` JSON error | No | Disabled |
| GET | `/api/placement/review/export` | Export reviewer decisions | None | `404` JSON error | No | Disabled |

## Examples

Replace `sample.pdf` with the path to a text-based résumé you are authorized to process. Use `curl.exe` in Windows PowerShell and keep each example on a single line.

```sh
curl http://127.0.0.1:8022/api/health
curl http://127.0.0.1:8022/api/placement/skill-profiles
curl -F 'resume=@sample.pdf;type=application/pdf' http://127.0.0.1:8022/api/placement/skill-profiles/full-stack/analyze
curl -F 'message=What skills carry the most weight for Backend Developer?' -F 'use_llm=false' http://127.0.0.1:8022/api/copilot/chat
curl -F 'resume=@sample.pdf;type=application/pdf' -F 'role=Backend Developer' -F 'job_description=Build and test REST APIs in Python, design SQL queries, validate request inputs, and document application behavior for the development team.' http://127.0.0.1:8022/api/analyze
```

Uploads use `multipart/form-data` and accept PDF or DOCX up to 10 MB. A Custom JD role must be 2–120 characters. The job description must contain at least 80 characters and 12 words, up to 30,000 characters, and describe concrete requirements. Configure `GROQ_API_KEY` before trying the Custom JD example. Typical errors include `413` for oversized files, `415` for unsupported format or signature, `422` for invalid inputs or unreadable text, `502` for extraction failure, and `503` for unavailable configuration.

[Back to the README](../README.md)
