import argparse
from pathlib import Path

from app.jd_analysis import build_outputs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze historical job descriptions without calling an LLM.")
    parser.add_argument("--input", type=Path, default=Path("job_descriptions"), help="Root folder scanned recursively")
    parser.add_argument("--output", type=Path, default=Path("outputs/job_description_analysis"), help="Report output folder")
    args = parser.parse_args(argv)
    if not args.input.is_dir():
        parser.error(f"Input directory does not exist: {args.input}")
    report = build_outputs(args.input, args.output)
    print(f"Discovered {report['files_discovered']} files; processed {report['successfully_processed']}; "
          f"roles {report['unique_normalized_roles']}. Reports: {args.output.resolve()}")


if __name__ == "__main__":
    main()
