import re
import unicodedata
from collections import defaultdict
from typing import Optional

import pandas as pd

from src.constants import REMIX_COLUMNS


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
    "10''",
    "10\"",
    "dance",
    "vox",
    "underground",
    "album",
    "main",
    "disco",
    "future rave",
    "100\\%",
    "disco",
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
    "'s king",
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
    "'s",
    "'s underground",
    "'s Drum 'n' Bass",
    "Steppers",
    "Coca-Cola Celebration",
    "Pride",
    "'s International",
    "Director's Cut Classic",
    "'s Let's Get Ravey",
    "'s Paradise",
    "'s Circle Motive",
    "'s Discotronic",
    "'s High",
    "Jon's B-side breakdown",
    "'s Peak Freak",
    "2 Step",
    "UK Funky",
    "sunrise",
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
    "re-",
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

# Compile remix keyword regex for leftmost match
REMIX_KW_RE = re.compile(rf"\b(?:{_kw_pattern})\b", re.IGNORECASE)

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
    name = name.replace("radio ", "")
    return name

def is_remix(track_name: Optional[str]) -> bool:
    normalized = normalize_track_name(track_name)
    return any(keyword in normalized for keyword in REMIX_KEYWORDS)

def extract_remixer(track_name: Optional[str]) -> Optional[str]:
    if not track_name:
        return None
    
    # Normalize dash characters (hyphen, en-dash, em-dash) to ASCII hyphen
    track_norm_dashes = re.sub(r"[–—−]", "-", track_name)

    # Prefer a dash that is separated by spaces on both sides (" - ")
    if " - " in track_norm_dashes:
        # take the right-most spaced dash as separator
        idx = track_norm_dashes.rfind(" - ")
        remix_block_orig = track_norm_dashes[idx + 3 :].strip()
    else:
        # Fallback: scan dashes right->left and pick the first candidate
        # whose normalized text contains a remix keyword.
        dash_positions = [m.start() for m in re.finditer(r"-", track_norm_dashes)]
        remix_block_orig = None
        for pos in reversed(dash_positions):
            candidate = track_norm_dashes[pos + 1 :].strip()
            if REMIX_KW_RE.search(normalize_track_name(candidate)):
                remix_block_orig = candidate
                break

        if remix_block_orig is None:
            # Try parentheses fallback like "Song (Artist Remix)"
            paren_match = re.search(r"\(([^()]*?)\)\s*$", track_norm_dashes)
            if paren_match and REMIX_KW_RE.search(normalize_track_name(paren_match.group(1))):
                remix_block_orig = paren_match.group(1).strip()

        if remix_block_orig is None:
            # Try square brackets fallback like "Song [Artist Remix]"
            bracket_match = re.search(r"\[([^\[\]]*?)\]\s*$", track_norm_dashes)
            if bracket_match and REMIX_KW_RE.search(normalize_track_name(bracket_match.group(1))):
                remix_block_orig = bracket_match.group(1).strip()


        if remix_block_orig is None:
            return None  # no remix block found
    remix_block_norm = normalize_track_name(remix_block_orig)

    # 2) Find leftmost remix keyword
    kw_match = REMIX_KW_RE.search(remix_block_norm)
    if not kw_match:
        return None

    # 3) Everything left of the first remix keyword is the remixer
    remixer_norm = remix_block_norm[:kw_match.start()].strip()

    # 3b) Remove trailing parenthetical fragments like that
    # can appear between the remixer and the keyword.
    remixer_norm = re.sub(r"\s*\([^)]*\)\s*$", "", remixer_norm).strip()

    # 4) Strip trailing separators
    remixer_norm = re.sub(r"[\s\-–—/]+$", "", remixer_norm).strip()

    # 4b) Remove any trailing remix phrases (like "'s acid journey", "full vocal", "radio", etc.)
    # Use the TRAILING_REMIX_PHRASES list (longest-first) for robust trimming.
    rem_norm_temp = remixer_norm
    for phrase in TRAILING_REMIX_PHRASES:
        if not phrase:
            continue
        ph = phrase.lower().strip()
        if ph and rem_norm_temp.endswith(ph):
            rem_norm_temp = rem_norm_temp[: -len(ph)].rstrip()
            break
    remixer_norm = rem_norm_temp.strip()

    # 5) Optional: remove leading "feat.", "ft.", "featuring" if present inside remix block
    remixer_norm = re.sub(
        r"^(feat\.?|ft\.?|featuring)\s+", "", remixer_norm, flags=re.IGNORECASE
    ).strip()

    if not remixer_norm:
        return None

    # 6) Map back to original formatting
    start_idx = remix_block_orig.lower().find(remixer_norm.lower())
    if start_idx == -1:
        return remixer_norm.title()

    remixer_orig = remix_block_orig[start_idx:start_idx + len(remixer_norm)]
    rem_final = remixer_orig.strip()
    # If we accidentally captured a trailing opening parenthesis or similar
    # leftover (e.g. 'DJ Naughty ('), strip it.
    rem_final = re.sub(r"\s*\($", "", rem_final)
    if rem_final:
        return rem_final

    # Fallback: return a title-cased normalized name
    return remixer_norm.title()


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

        # get top tracks for this remixer by plays
        top_tracks = (
            group.groupby(["track_name", "artistName"], as_index=False)["plays"]
            .sum()
            .sort_values("plays", ascending=False)
            .head(REMIX_COLUMNS)
            .reset_index(drop=True)
        )

        row = {
            "remixer": remixer,
            "plays": total_plays,
            "total_remixes": total_remixes,
        }

        # Fill columns
        for i in range(REMIX_COLUMNS):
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
