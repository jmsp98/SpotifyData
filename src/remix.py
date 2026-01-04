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
    "",
    "full vocal",
    "extended",
    "club",
    "cruise",
    "dub",
    "LP",
    "radio",
    "12\"",
    "12''",
    "12\" dance",
    "12\" disco",
    "12\" original",
    "12\" choice",
    "12\" autobahn",    
    "original",
    "Original Extended 12-Inch",
    "club 12\"",
    "original 12\"",
    "special 12\"",
    "extended",
    "classic vocal",
    "naked",
    "garage",
    "sunday morning",
    "original re",
    "vocal",
    "classic club",
    "short",
    "festival",
    "single",
    "7\"",
    "7''",
    "7'' radio",
    "10''",
    "10\"",
    "dance",
    "vox",
    "extended radio",
    "original radio",
    "underground",
    "album",
    "main",
    "disco",
    "future rave",
    "100\\% radio",
    "disco radio",
    "3am",
    "jungle",
    "house",
    "original bump",
    "midnight snack",
    "rain",
    "cinematic way",
    "audiotree live",
    "'s acid journey",
    "'s midnight",
    "rattlesnake",
    "'s heavenly house",
    "'s disco",
    "'s king radio",
    "'s Herd",
    "live",
    "New Stereo",
    "Stereo",
    "classic",
    "uk",
    "spanish",
    "english",
    "shorter",
    "exotic disco",
]

# Remix keywords
REMIX_KEYWORDS = [
    "remix",
    "edit",
    "rework",
    "vip",
    "bootleg",
    "dub",
    "flip",
    "refix",
    "mix",
]

# Patterns to extract remixer substring (includes remix keyword)
# Build these automatically from REMIX_KEYWORDS so adding new keywords
# is reflected here without manual edits. Sort keywords longest→shortest to
_escaped_keywords = [re.escape(k) for k in sorted(REMIX_KEYWORDS, key=len, reverse=True)]
_kw_pattern = "|".join(_escaped_keywords)
REMIX_EXTRACT_PATTERNS = [
    rf"\(([^()]+?\s+(?:{_kw_pattern}))\)",
    rf"-\s*(.+?\s+(?:{_kw_pattern}))\s*$"
]

# Combined trailing phrases list, including all combinations of trailing phrases
# and remix keywords (both `phrase + keyword` and `keyword + phrase`),
# sorted longest → shortest so longer matches are removed first.
COMBINED_TRAILING = []
for phrase in TRAILING_PHRASES:
    for kw in REMIX_KEYWORDS:
        # phrase followed by keyword, e.g. "extended remix"
        COMBINED_TRAILING.append(f"{phrase} {kw}")
        # keyword followed by phrase, e.g. "remix extended"
        COMBINED_TRAILING.append(f"{kw} {phrase}")

# Use a set to deduplicate and then sort longest → shortest
TRAILING_REMIX_PHRASES = sorted(
    set(TRAILING_PHRASES) | set(REMIX_KEYWORDS) | set(COMBINED_TRAILING),
    key=len,
    reverse=True,
)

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


def remix_plays(df: pd.DataFrame = None, matches_df: pd.DataFrame = None) -> pd.DataFrame:
    """Return remix summary per remixer.

    Produces columns:
      - remixer: remixer name
      - plays: total plays (sum of plays for remixer)
      - total_remixes: number of distinct remixed tracks attributed to remixer
      - top1_title, top1_artist, ..., top5_title, top5_artist: top 5 remixes by plays

    Provide either `df` (raw streaming dataframe) or `matches_df` (the output
    of `remix_matches()`). If both provided, `matches_df` is used.
    """
    if matches_df is None:
        if df is None:
            return pd.DataFrame(columns=["remixer", "plays", "total_remixes"] + [f"top{i}_{t}" for i in range(1,6) for t in ("title","artist")])
        matches_df = remix_matches(df)

    if matches_df.empty:
        return pd.DataFrame(columns=["remixer", "plays", "total_remixes"] + [f"top{i}_{t}" for i in range(1,6) for t in ("title","artist")])

    rows = []
    # Group by remixer and build top-5 list
    for remixer, group in matches_df.groupby("remixer"):
        total_plays = int(group["plays"].sum())
        total_remixes = int(group[["track_name", "artistName"]].drop_duplicates().shape[0])

        # get top 5 tracks for this remixer by plays
        top_tracks = (
            group.groupby(["track_name", "artistName"], as_index=False)["plays"]
            .sum()
            .sort_values("plays", ascending=False)
            .head(5)
            .reset_index(drop=True)
        )

        row = {
            "remixer": remixer,
            "plays": total_plays,
            "total_remixes": total_remixes,
        }

        # Fill top 5 columns
        for i in range(5):
            col_title = f"top{i+1}_title"
            col_artist = f"top{i+1}_artist"
            if i < len(top_tracks):
                row[col_title] = top_tracks.loc[i, "track_name"]
                row[col_artist] = top_tracks.loc[i, "artistName"]
            else:
                row[col_title] = None
                row[col_artist] = None

        rows.append(row)

    remix_df = (
        pd.DataFrame(rows)
        .sort_values("plays", ascending=False)
        .reset_index(drop=True)
    )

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
