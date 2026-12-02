from pathlib import Path


def load_job_description(path: Path) -> str:
    try:
        job_description = path.read_text(encoding="utf-8").strip()
    except FileNotFoundError as exc:
        raise FileNotFoundError(
            f"Job description file not found: {path}. "
            "Create this file and add the job description."
        ) from exc
    except OSError as exc:
        raise OSError(
            f"Could not read job description file: {path}. "
            "Check that the file exists and is readable."
        ) from exc

    if not job_description:
        raise ValueError(
            f"Job description file is empty: {path}. "
            "Add a non-empty job description and try again."
        )

    return job_description
