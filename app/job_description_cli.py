import argparse
from pathlib import Path

from app.job_description_loader import load_job_description


DEFAULT_JOB_DESCRIPTION_PATH = (
    Path(__file__).resolve().parent.parent
    / "job_descriptions"
    / "software_developer.txt"
)


def parse_job_description(argv=None):
    parser = argparse.ArgumentParser(description="Rank resumes against a job description.")
    parser.add_argument(
        "--job-description",
        type=Path,
        default=DEFAULT_JOB_DESCRIPTION_PATH,
        help=f"Path to a UTF-8 job description text file (default: {DEFAULT_JOB_DESCRIPTION_PATH})",
    )
    arguments = parser.parse_args(argv)

    try:
        return load_job_description(arguments.job_description)
    except (OSError, ValueError) as error:
        parser.error(str(error))
