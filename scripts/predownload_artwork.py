#!/usr/bin/env python3
"""Pre-download all-time top artist artwork, with explicit permission."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from src.artwork import ArtworkService
from src.dashboard.components import rank_top_artists
from src.pipeline.loader import DATA_DIR
from src.pipeline.runner import RunPipeline
from src.pipeline.sources import compute_source_hash


def preset_artists(data: dict) -> list[str]:
    """Select artists from the all-time top ten ranking.

    :param data: Pipeline outputs for the complete history
    :return: Deduplicated non-empty artist names
    """
    expanded = data["expanded_valid_plays"]
    names = set(rank_top_artists(expanded, n=10)["artistName"])
    return sorted(name for name in names if isinstance(name, str) and name.strip())


def main() -> int:
    """Ask for permission or revocation before opening any history or service.

    :return: Zero on completion or cancellation, otherwise nonzero
    """
    print(
        "Optional artist artwork from TheAudioDB (https://www.theaudiodb.com/).\n"
        "If you agree, artist names in the all-time top 10 ranking are sent "
        "to TheAudioDB over the internet. TheAudioDB "
        "can also see your IP address. Cached images and lookup results are "
        "kept locally for a limited time.\n"
        "Permission is remembered for background artwork requests. You can turn "
        "permission off and delete cached artwork in the dashboard or here. "
        "While artwork is off, no new requests are scheduled. A request already "
        "authorised may still start or finish; an in-flight request cannot be recalled. "
        "Images already sent to your browser may remain visible until a later update.\n"
        "Close the dashboard before using this command; it shares the artwork cache."
    )
    try:
        answer = input("Type yes to agree, disable to turn off, or Enter to cancel: ")
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled. No changes were made.")
        return 0
    answer = answer.strip().lower()
    if answer not in {"yes", "disable"}:
        print("Cancelled. No changes were made.")
        return 0

    try:
        service = ArtworkService()
    except Exception:
        print(
            "Artwork storage could not be opened. Close the dashboard or other "
            "artwork command, check storage and try again. An earlier permission "
            "may still be enabled; retry turning it off if needed."
        )
        return 1

    status = 0
    try:
        if answer == "disable":
            service.set_consent(False)
            print("Artwork permission is off and cached artwork was deleted.")
        elif service.consent_recovery_required:
            print(
                "Artwork permission needs recovery. Run this command again and "
                "type disable before enabling artwork."
            )
            status = 1
        else:
            print("Reading local history and finding the all-time top artists...")
            data_dir = PROJECT_ROOT / DATA_DIR
            pipeline = RunPipeline(data_dir=data_dir)
            pipeline.run()
            names = preset_artists(pipeline.get_all_data())
            if pipeline.source_hash != compute_source_hash(data_dir):
                raise RuntimeError("History changed during processing")
            service.set_consent(True)
            print(f"Checking {len(names)} artists. Cached results will be reused.")
            unavailable = 0
            for index, name in enumerate(names, 1):
                if service.fetch_artist(name).result() is None:
                    unavailable += 1
                if service.cache_failed:
                    raise RuntimeError("Artwork storage failed")
                print(f"Checked {index} of {len(names)}.", flush=True)
            print(f"Finished. Artwork was unavailable for {unavailable} artists.")
    except KeyboardInterrupt:
        print("\nStopped. Permission may still be enabled; turn it off if desired.")
        status = 1
    except Exception:
        print(
            "Could not complete the artwork operation. Permission or cache deletion "
            "may not have been saved. Check storage and history, then retry; "
            "choose disable to turn permission off."
        )
        status = 1
    finally:
        try:
            service.close()
        except Exception:
            print(
                "Could not close artwork storage safely. Retry turning permission off."
            )
            status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(main())
