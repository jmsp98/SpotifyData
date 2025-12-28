import re
import unicodedata
from collections import defaultdict
from typing import Optional

import pandas as pd

# ============================================================
# Constants
# ============================================================

REMIX_KEYWORDS = {
    "remix",
    "edit",
    "rework",
    "vip",
    "bootleg",
    "dub",
    "version",
    "flip",
    "mix",
}

REMIX_EXTRACT_PATTERNS = [
    r"\(([^()]+?)\s+(remix|edit|rework|vip|bootleg|dub|mix)\)",
    r"-\s*([^()-]+?)\s+(remix|edit|rework|vip|bootleg|dub|mix)",
]

GENERIC_REMIX_TERMS = {
    "original",
    "extended",
    "radio",
    "club",
    "album",
    "single",
    "clean",
    "explicit",
    "instrumental",
    "live",
    # "full",
    # "vocal",
}

# ============================================================
# Helpers
# ============================================================

def normalize_track_name(name: Optional[str]) -> str:
    if not name:
        return ""
    name = unicodedata.normalize("NFKD", name)
    name = name.encode("ascii", "ignore").decode()
    name = name.lower()
    name = re.sub(r"\s+", " ", name).strip()
    return name

def is_remix(track_name: Optional[str]) -> bool:
    name = normalize_track_name(track_name)
    return any(keyword in name for keyword in REMIX_KEYWORDS)

def extract_remixer(track_name: Optional[str]) -> Optional[str]:
    name = normalize_track_name(track_name)
    for pattern in REMIX_EXTRACT_PATTERNS:
        match = re.search(pattern, name)
        if match:
            return match.group(1).strip()
    return None

def is_generic_remixer(name: str) -> bool:
    return bool(set(name.split()) & GENERIC_REMIX_TERMS)

def get_remixer(track_name: Optional[str]) -> Optional[str]:
    """
    Return the remixer name if the track is a remix, preserving original formatting.
    Uses all existing heuristics, but adjusts the final string to match the original track name.
    """
    if not is_remix(track_name):
        return None

    remixer = extract_remixer(track_name)  # still works on normalized string
    if not remixer or is_generic_remixer(remixer):
        return None

    # Preserve original formatting by finding the substring in the original track name
    start_idx = track_name.lower().find(remixer.lower())
    if start_idx != -1:
        return track_name[start_idx:start_idx + len(remixer)]

    # fallback: title-case if something went wrong
    return remixer.title()


# ============================================================
# Public API
# ============================================================

def remix_plays(df: pd.DataFrame) -> pd.DataFrame:
    """
    Aggregate total plays by remixer.
    Returns DataFrame with remixer and plays.
    """
    remixer_plays = defaultdict(int)

    for track_name in df["trackName"]:
        remixer = get_remixer(track_name)
        if remixer:
            remixer_plays[remixer] += 1

    if not remixer_plays:
        return pd.DataFrame(columns=["remixer", "plays"])

    remix_df = pd.DataFrame({
        "remixer": remixer_plays.keys(),
        "plays": remixer_plays.values()
    }).sort_values("plays", ascending=False).reset_index(drop=True)

    return remix_df

def remix_matches(df: pd.DataFrame) -> pd.DataFrame:
    """
    One row per remix track.
    Columns: track_name, original_artist, remixer, plays
    """
    rows = []

    for track_name, artist in zip(df["trackName"], df["artistName"]):
        remixer = get_remixer(track_name)
        if remixer:
            rows.append({
                "track_name": track_name,
                "original_artist": artist,
                "remixer": remixer
            })

    if not rows:
        return pd.DataFrame(columns=["track_name", "original_artist", "remixer", "plays"])

    remix_tracks_df = (
        pd.DataFrame(rows)
        .groupby(["track_name", "original_artist", "remixer"], as_index=False)
        .size()
        .rename(columns={"size": "plays"})
        .sort_values("plays", ascending=False)
        .reset_index(drop=True)
    )

    return remix_tracks_df

def remix_filtered_out(df: pd.DataFrame) -> pd.DataFrame:
    """
    Tracks detected as remix but filtered out (no remixer info or generic remix).
    One row per song.
    Columns: track_name, original_artist, plays
    """
    rows = []

    for track_name, artist in zip(df["trackName"], df["artistName"]):
        if is_remix(track_name) and get_remixer(track_name) is None:
            rows.append({
                "track_name": track_name,
                "original_artist": artist
            })

    if not rows:
        return pd.DataFrame(columns=["track_name", "original_artist", "plays"])

    filtered_df = (
        pd.DataFrame(rows)
        .groupby(["track_name", "original_artist"], as_index=False)
        .size()
        .rename(columns={"size": "plays"})
        .sort_values("plays", ascending=False)
        .reset_index(drop=True)
    )

    return filtered_df
