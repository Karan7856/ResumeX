FROM python:3.10-slim-bookworm@sha256:5be5aaecb962a41567bc8041f1e9e3432cb085b037fe057f9a562630b2e4b370

ARG RESUMEX_VERSION=local
ARG RESUMEX_REVISION=unknown
LABEL org.opencontainers.image.source="https://github.com/Karan7856/ResumeX" \
      org.opencontainers.image.title="ResumeX backend" \
      org.opencontainers.image.description="Public ResumeX FastAPI backend for resume analysis and career roadmap evidence." \
      org.opencontainers.image.documentation="https://github.com/Karan7856/ResumeX/blob/main/docs/API.md" \
      org.opencontainers.image.version="${RESUMEX_VERSION}" \
      org.opencontainers.image.revision="${RESUMEX_REVISION}"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    RESUMEX_CONTEXTUAL_ROADMAP=1 \
    RESUMEX_CONTEXTUAL_REMOTE=0 \
    RESUMEX_CONTEXTUAL_SHADOW=0 \
    RESUMEX_HYBRID_ROADMAP=0

WORKDIR /opt/resumex

COPY requirements.txt requirements-container-constraints.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt -c requirements-container-constraints.txt \
    && python -m pip check \
    && groupadd --gid 10001 resumex \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin resumex

COPY app/ ./app/
COPY THIRD-PARTY-NOTICES.md ./

USER 10001:10001
EXPOSE 8022
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8022/api/health', timeout=2).close()"]

CMD ["python", "-m", "uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8022"]
