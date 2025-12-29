import re
import unicodedata
from collections import defaultdict
from typing import Optional

import pandas as pd

# ============================================================
# Constants
# ============================================================

# Long trailing phrases
TRAILING_PHRASES = [
    "full vocal mix",
    "extended remix",
    "extended mix",
    "club remix",
    "cruise mix",
    "dub mix",
    "LP mix",
    "club mix",
    "radio edit",
    "radio mix",
    "12\" mix",
    "12'' mix",
    "12\" remix",
    "12\" edit",
    "12\" dance mix",
    "12\" disco mix",
    "12\" original mix",
    "12\" choice mix",
    "12\" autobahn edit",    
    "original mix",
    "Original Extended 12-Inch Mix",
    "club 12\" mix",
    "original 12\" mix",
    "special 12\" mix",
    "extended dub",
    "classic vocal remix",
    "naked edit",
    "garage remix",
    "sunday morning remix",
    "original re edit",
    "vocal mix",
    "classic club mix",
    "short edit",
    "festival mix",
    "single edit",
    "7\" edit",
    "7'' edit",
    "7\" mix",
    "7'' mix",
    "7\" remix",
    "10'' mix",
    "10\" mix",
    "dance remix",
    "vox mix",
    "extended radio edit",
    "original radio edit",
    "underground remix",
    "album mix",
    "main mix",
    "disco mix",
    "future rave remix",
    "100\\% radio mix",
    "disco radio edit",
    "3am remix",
    "jungle remix",
    "house mix",
    "radio remix",
]

# Remix keywords
REMIX_KEYWORDS = [
    "remix",
    "edit",
    "rework",
    "vip",
    "bootleg",
    "dub",
    "version",
    "flip",
    "mix",
]

# Combined trailing phrases list, sorted longest → shortest
TRAILING_REMIX_PHRASES = sorted(TRAILING_PHRASES + REMIX_KEYWORDS, key=len, reverse=True)

# Patterns to extract remixer substring (includes remix keyword)
REMIX_EXTRACT_PATTERNS = [
    r"\(([^()]+?\s+(?:remix|edit|rework|vip|bootleg|dub|mix))\)",
    r"-\s*([^()-]+?\s+(?:remix|edit|rework|vip|bootleg|dub|mix))",
]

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
    normalized = normalize_track_name(track_name)
    return any(keyword in normalized for keyword in REMIX_KEYWORDS)

def extract_remixer(track_name: Optional[str]) -> Optional[str]:
    """
    Extract remixer substring including the remix keyword.
    Then remove any trailing phrases (like 'Full Vocal Mix', 'Extended Remix', 'Cruise Mix', or remix keywords)
    """
    if not track_name:
        return None

    normalized = normalize_track_name(track_name)

    for pattern in REMIX_EXTRACT_PATTERNS:
        match = re.search(pattern, normalized)
        if match:
            remixer_norm = match.group(1).strip()

            # locate substring in original track name to preserve formatting
            start_idx = track_name.lower().find(remixer_norm.lower())
            if start_idx == -1:
                return remixer_norm.title()  # fallback

            remixer_orig = track_name[start_idx:start_idx + len(remixer_norm)]
            trailing_lower = remixer_orig.lower()

            # Remove trailing phrases longest → shortest
            for phrase in TRAILING_REMIX_PHRASES:
                phrase_lower = phrase.lower()
                if trailing_lower.endswith(phrase_lower):
                    remixer_orig = remixer_orig[: -len(phrase)].rstrip()
                    break  # only remove the first matching trailing phrase

            return remixer_orig.strip()

    return None

def is_generic_remixer(name: str) -> bool:
    # Consider generic if it exactly matches a trailing phrase or remix keyword
    return name.lower() in [p.lower() for p in TRAILING_REMIX_PHRASES]

def is_year_remixer(name: str) -> bool:
    """
    Return True if name is a year between 1900 and 2200
    """
    if not name:
        return False
    try:
        year = int(name)
        return 1900 <= year <= 2200
    except ValueError:
        return False

def get_remixer(track_name: Optional[str]) -> Optional[str]:
    """
    Return the remixer name if detected, preserving original formatting.
    """
    if not is_remix(track_name):
        return None

    remixer = extract_remixer(track_name)
    if not remixer or is_generic_remixer(remixer):
        return None
    
    if is_year_remixer(remixer):
        return None

    return remixer

# ============================================================
# Public API
# ============================================================

def remix_plays(df: pd.DataFrame) -> pd.DataFrame:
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
    rows = []

    for track_name, artist in zip(df["trackName"], df["artistName"]):
        remixer = get_remixer(track_name)
        if remixer:
            rows.append({
                "track_name": track_name,
                "artistName": artist,
                "remixer": remixer
            })

    if not rows:
        return pd.DataFrame(columns=["track_name", "artistName", "remixer", "plays"])

    remix_tracks_df = (
        pd.DataFrame(rows)
        .groupby(["track_name", "artistName", "remixer"], as_index=False)
        .size()
        .rename(columns={"size": "plays"})
        .sort_values("plays", ascending=False)
        .reset_index(drop=True)
    )

    return remix_tracks_df

def remix_filtered_out(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    for track_name, artist in zip(df["trackName"], df["artistName"]):
        if is_remix(track_name) and get_remixer(track_name) is None:
            rows.append({
                "track_name": track_name,
                "artistName": artist
            })

    if not rows:
        return pd.DataFrame(columns=["track_name", "artistName", "plays"])

    filtered_df = (
        pd.DataFrame(rows)
        .groupby(["track_name", "artistName"], as_index=False)
        .size()
        .rename(columns={"size": "plays"})
        .sort_values("plays", ascending=False)
        .reset_index(drop=True)
    )

    return filtered_df
