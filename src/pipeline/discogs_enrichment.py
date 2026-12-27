"""Coordinate the local Discogs masters lookup with the listening history."""

import hashlib
import json
import logging
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

import pandas as pd

from src.pipeline import discogs_lookup
from src.pipeline.discogs_lookup import build_discogs_lookup, read_discogs_lookup
from src.pipeline.genre_snapshot import read_genre_snapshot

logger = logging.getLogger(__name__)

DUMP_DIR = Path("data/discogs")
LOOKUP = Path("data/cache/discogs_lookup.json")
STATE = Path("data/cache/discogs_lookup_state.json")
GENRE_SNAPSHOT = Path("data/cache/discogs_genres.json")
WARNING = (
    "Discogs classifications may be incomplete: the local masters dump could not "
    "be used to update the lookup. Existing classifications are shown where available."
)


class DiscogsEnrichment:
    """Refresh and read the private album lookup for one dashboard launch."""

    def __init__(self, history_hash: str) -> None:
        """Inspect local inputs for the given history digest.

        :param history_hash: Digest of the current raw history files
        """
        self._history_hash = history_hash
        self._dump = None
        self._dump_revision = None
        self._lookup_hash = None
        self._lookup = {}
        self.genre_decisions, self._genre_fingerprint, saved_lookup = (
            read_genre_snapshot(GENRE_SNAPSHOT)
        )
        try:
            # Covers the lookup builder and this module's output shape, so a code
            # change to either invalidates the lookup and the pipeline cache.
            self._matching_revision = hashlib.sha256(
                Path(discogs_lookup.__file__).read_bytes() + Path(__file__).read_bytes()
            ).hexdigest()
        except OSError:
            self._matching_revision = None
        dump_readable = False
        try:
            dumps = sorted(DUMP_DIR.glob("*masters.xml.gz"))
            if dumps:
                self._dump = dumps[-1]
                info = self._dump.stat()
                self._dump_revision = [str(self._dump), info.st_size, info.st_mtime_ns]
                with self._dump.open("rb"):
                    dump_readable = True
        except OSError:
            logger.warning(
                "Cannot inspect the local Discogs masters dump", exc_info=True
            )
        if saved_lookup is not None:
            self._lookup = saved_lookup
            self._lookup_hash = self._genre_fingerprint
        else:
            try:
                self._lookup = read_discogs_lookup(LOOKUP)
                self._lookup_hash = hashlib.sha256(LOOKUP.read_bytes()).hexdigest()
            except (OSError, ValueError, KeyError, TypeError):
                # A malformed legacy lookup must not block startup.
                self._lookup = {}
                self._lookup_hash = None
        try:
            state = json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = None
        self.needs_refresh = (
            saved_lookup is None
            and dump_readable
            and (
                self._lookup_hash is None
                or self._matching_revision is None
                or state != self._state()
            )
        )
        self.warning = None if dump_readable else WARNING

    def _state(self) -> dict:
        """Return non-sensitive input revisions for refresh decisions."""
        return {
            "history_hash": self._history_hash,
            "dump_revision": self._dump_revision,
            "lookup_hash": self._lookup_hash,
            "matching_revision": self._matching_revision,
        }

    @property
    def fingerprint(self) -> str:
        """Return a digest of lookup, dump, history and availability state."""
        revisions = [self._state(), self.warning]
        if self._genre_fingerprint is not None:
            revisions.append(self._genre_fingerprint)
        return hashlib.sha256(
            json.dumps(revisions, sort_keys=True).encode()
        ).hexdigest()

    def enrich(self, albums: pd.DataFrame) -> pd.DataFrame:
        """Refresh if needed and return classification rows for album keys.

        :param albums: Distinct original album and artist pairs
        :return: Album keys and independent match, ambiguity, genre and style fields
        """
        if self.needs_refresh:
            try:
                LOOKUP.parent.mkdir(parents=True, exist_ok=True)
                # A failed or interrupted build must be retried on the next launch.
                STATE.unlink(missing_ok=True)
                build_discogs_lookup(self._dump, albums, LOOKUP)
                self._lookup = read_discogs_lookup(LOOKUP)
                self._lookup_hash = hashlib.sha256(LOOKUP.read_bytes()).hexdigest()
                STATE.write_text(json.dumps(self._state()), encoding="utf-8")
                self.warning = None
                self.needs_refresh = False
            except (
                OSError,
                ValueError,
                ET.ParseError,
                EOFError,
                zlib.error,
                StopIteration,
            ):
                logger.warning(WARNING, exc_info=True)
                self.warning = WARNING
        rows = []
        for album, artist in albums.itertuples(index=False, name=None):
            classification = self._lookup.get((album, artist))
            rows.append(
                {
                    "albumName": album,
                    "artistName": artist,
                    **(
                        classification
                        if classification is not None
                        else {
                            "matched": None,
                            "ambiguous": None,
                            "genres": [],
                            "styles": [],
                            "year": None,
                        }
                    ),
                }
            )
            rows[-1]["discogsMasterYear"] = rows[-1].pop("year")
        frame = pd.DataFrame(
            rows,
            columns=[
                "albumName",
                "artistName",
                "matched",
                "ambiguous",
                "genres",
                "styles",
                "discogsMasterYear",
            ],
        )
        # Nullable integer keeps years as whole numbers next to missing values.
        # Named apart from the play-year column ("year") to avoid a runner clash.
        frame["discogsMasterYear"] = frame["discogsMasterYear"].astype("Int64")
        return frame
