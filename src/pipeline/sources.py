"""Identity of the ordered audio source bytes read during one pass."""

import hashlib
from pathlib import Path

PATTERN = "Streaming_History_Audio_*.json"


class SourceChangedError(RuntimeError):
    """The selected history files changed while the dashboard was starting."""

    def __init__(self) -> None:
        super().__init__(
            "Your history files changed while starting. Stop changing files and relaunch."
        )


def source_files(data_dir: Path) -> list[Path]:
    """Return matching paths in loading order.

    :param data_dir: Directory containing the history files
    :return: Sorted matching paths
    """
    return sorted(data_dir.glob(PATTERN))


def update_source_hash(hasher, path: Path, contents: bytes) -> str:
    """Add a length-framed filename and content digest to a source identity.

    :param hasher: Aggregate SHA-256 object
    :param path: Source path
    :param contents: Exact bytes read from the source
    :return: Hex digest of the individual source bytes
    """
    name = path.name.encode("utf-8")
    digest = hashlib.sha256(contents).digest()
    hasher.update(len(name).to_bytes(8, "big"))
    hasher.update(name)
    hasher.update(digest)
    return digest.hex()


def compute_source_hash(data_dir: Path) -> str:
    """Hash the bytes read in one pass, checking for source-set changes.

    :param data_dir: Directory containing the history files
    :return: Digest of matching names and bytes
    """
    files = source_files(data_dir)
    hasher = hashlib.sha256()
    try:
        for path in files:
            update_source_hash(hasher, path, path.read_bytes())
    except FileNotFoundError:
        if source_files(data_dir) != files:
            raise SourceChangedError() from None
        raise
    if source_files(data_dir) != files:
        raise SourceChangedError()
    return hasher.hexdigest()
