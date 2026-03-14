#!/usr/bin/env python3
"""Command-line entrypoint for running the Spotify data pipeline."""

from pathlib import Path
import argparse
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.run_pipeline import RunPipeline


def _build_parser() -> argparse.ArgumentParser:
    """Build CLI parser for pipeline execution options."""
    parser = argparse.ArgumentParser(
        description="Run Spotify history analysis pipeline"
    )
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=Path("data/processed"),
        help="Directory for output artifacts (default: data/processed)",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Compute pipeline outputs without writing files",
    )
    return parser


def main() -> None:
    """CLI entrypoint."""
    parser = _build_parser()
    args = parser.parse_args()

    pipeline = RunPipeline(save_dir=args.save_dir)
    pipeline.run(save=not args.no_save)


if __name__ == "__main__":
    main()
