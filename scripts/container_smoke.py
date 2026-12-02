"""Probe the public API inside a running container without network access."""

import json
import os
import time
from io import BytesIO
from urllib.error import URLError
from urllib.request import Request, urlopen

from docx import Document


BASE = "http://127.0.0.1:8022"
ROLE = "full-stack"


def read_json(path, data=None, headers=None):
    request = Request(BASE + path, data=data, headers=headers or {})
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def wait_until_healthy():
    deadline = time.monotonic() + 30
    while True:
        try:
            return read_json("/api/health")
        except (URLError, TimeoutError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(1)


def analyze_synthetic_resume():
    document = Document()
    document.add_heading("Synthetic Candidate", level=1)
    document.add_heading("Projects", level=2)
    document.add_paragraph(
        "Built a Python and FastAPI REST API for a book inventory and "
        "implemented PostgreSQL persistence for book records. Built a React "
        "dashboard with a responsive search view."
    )
    stream = BytesIO()
    document.save(stream)
    boundary = "resumex-smoke-boundary"
    part = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="resume"; filename="synthetic.docx"\r\n'
        "Content-Type: application/vnd.openxmlformats-officedocument.wordprocessingml.document\r\n\r\n"
    ).encode()
    return read_json(
        f"/api/placement/skill-profiles/{ROLE}/analyze",
        part + stream.getvalue() + f"\r\n--{boundary}--\r\n".encode(),
        {"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )


def main():
    assert os.getuid() != 0, "API image must run as a non-root user"
    assert not os.getenv("GROQ_API_KEY"), "Smoke test must run without a provider key"
    assert wait_until_healthy() == {"status": "ok"}
    print("Health endpoint passed")
    result = analyze_synthetic_resume()
    assert result["profile_id"] == ROLE
    assert 0 < result["score"] <= 100
    assert result["criteria"] and result["roadmap"] and result["learning"]
    print("Synthetic DOCX role analysis passed (score, criteria, roadmap, learning)")


if __name__ == "__main__":
    main()
