# scripts/remix_utils.py
import re
import pandas as pd
from pathlib import Path
import logging

logger = logging.getLogger(__name__)

# Keywords indicating remixes or edits
REMIX_KEYWORDS = [
    "remix", "edit", "re-edit", "rework", "mix", "version", "vip"
]

# Generic non-artist labels to ignore
IGNORE_ARTIST_LABELS = [
    "original", "extended", "radio", "club", "dub", "disco",
    "single", "instrumental", "version"
]

def add_remix_metadata(df):
    """
    Detect remixes and extract the remix artist.
    Returns the filtered dataframe with only detected remixes and a 'remixArtist' column.
    """
    # Only keep tracks with a dash followed by a keyword
    pattern = re.compile(r" - .*(" + "|".join(REMIX_KEYWORDS) + r")", re.IGNORECASE)
    remix_mask = df["trackName"].str.contains(pattern)
    remix_df = df[remix_mask].copy()

    known_artists = sorted(df["artistName"].dropna().unique(), key=lambda x: -len(x))

    remix_df["remixArtist"] = remix_df["trackName"].apply(
        lambda x: extract_remix_artist(x, known_artists)
    )

    # Keep only rows with a valid remixArtist
    remix_df = remix_df[remix_df["remixArtist"].notna()]
    return remix_df

def extract_remix_artist(track_name, known_artists):
    """
    Extract the remix artist from a track name.
    Strategy:
    1. Look for known artist names in the substring between last dash and keyword.
    2. Otherwise, extract substring between last dash and first remix keyword.
    3. Clean and filter generic labels and short false positives.
    """
    if not isinstance(track_name, str):
        return None

    # Split on dash
    parts = track_name.rsplit(" - ", 1)
    if len(parts) < 2:
        return None  # No dash, can't be a remix

    candidate = parts[1]

    # Find the leftmost keyword in candidate
    keyword_match = None
    for kw in REMIX_KEYWORDS:
        m = re.search(r"\b" + re.escape(kw) + r"\b", candidate, re.IGNORECASE)
        if m:
            keyword_match = m
            break
    if not keyword_match:
        return None

    # Take everything before keyword
    artist_candidate = candidate[:keyword_match.start()].strip()

    # Ignore empty, very short, or generic mix labels
    if len(artist_candidate) < 2:
        return None

    if artist_candidate.lower() in IGNORE_ARTIST_LABELS:
        return None

    # Remove trailing numbers/dates unless part of artist like 2fox or 5&Dime
    artist_candidate = artist_candidate.strip()
    if artist_candidate in ["", "&", "-", "''"]:
        return None

    # Match against known artists (longest first)
    for artist in known_artists:
        if artist.lower() in artist_candidate.lower():
            return artist

    return artist_candidate

def aggregate_most_played_remix_artists(remix_df, output_dir: Path):
    """
    Compile remix artist stats:
    remixArtist, unique number of remixes, total plays, total minutes, most played remix song
    """
    if remix_df.empty:
        logger.info("No remixes found.")
        return pd.DataFrame()

    grouped = (
        remix_df.groupby("remixArtist")
        .agg(
            unique_remixes=("trackName", "nunique"),
            total_plays=("trackName", "size"),
            total_minutes=("msPlayed", lambda x: x.sum() / 60000)
        )
        .reset_index()
    )

    # Most played remix per artist
    top_track = (
        remix_df.groupby(["remixArtist", "trackName"])
        .size()
        .reset_index(name="plays")
        .sort_values(["remixArtist", "plays"], ascending=[True, False])
        .drop_duplicates(subset=["remixArtist"])
        .set_index("remixArtist")["trackName"]
    )

    grouped["most_played_remix"] = grouped["remixArtist"].map(top_track)

    output_path = output_dir / "most_played_remix_artists.csv"
    grouped.to_csv(output_path, index=False)
    logger.info(f"Saved remix artist stats to {output_path}")
    return grouped
