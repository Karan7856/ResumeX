# Public edition architecture

The React frontend uses a FastAPI backend. Generic résumé scoring and roadmap evidence are computed locally from an uploaded PDF or DOCX. The frontend builds schedules and exports the roadmap as a PDF. Custom JD analysis optionally uses Groq for structured extraction.

University placement and reviewer endpoints are disabled in the public edition. This snapshot ships synthetic test fixtures only.
