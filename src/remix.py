import re
from typing import Optional

import pandas as pd

from src.constants import REMIX_KEYWORDS, REMIX_COLUMNS, TRAILING_REMIX_PHRASES, SINGLE_ARTIST_EXCEPTIONS, WORD_SEPARATORS
from src.text_utils import canonicalise_remixer, normalise_track_name

# Patterns to extract remixer substring (includes remix keyword)
_escaped_keywords = [re.escape(k) for k in sorted(REMIX_KEYWORDS, key=len, reverse=True)]
_kw_pattern = "|".join(_escaped_keywords)

# Compile remix keyword regex for leftmost match.
REMIX_KW_RE = re.compile(rf"(?<!\w)(?:{_kw_pattern})(?![\w-])", re.IGNORECASE)


def extract_remix_artist(track_name: str, sorted_artists_with_lower: list[tuple[str, str]]) -> Optional[str]:
    """Extract remix artist from track name by matching against known artists.
    
    Searches for remix keywords inside parentheses/brackets, extracts the text to the left
    of the keyword within those parentheses/brackets, and matches against known artists (longest match first).
    
    Example:
        "Flowers (Sunship Radio Edit)" with known artists ["Sunship"]
        -> Returns "Sunship" (keyword "Edit" found in parentheses, "Sunship Radio" to the left)
    
    :param track_name: Track name to analyze
    :param sorted_artists_with_lower: List of (artist, artist_lower) tuples, pre-sorted by length descending
    :return: Matched remix artist name or None if no match found
    """
    if not track_name or not sorted_artists_with_lower:
        return None
    
    # Find all parentheses and brackets
    paren_matches = list(re.finditer(r'\(([^()]+)\)', track_name))
    bracket_matches = list(re.finditer(r'\[([^\[\]]+)\]', track_name))
    all_matches = paren_matches + bracket_matches
    
    if not all_matches:
        return None
    
    # Check each parenthesis/bracket for remix keywords
    for match in all_matches:
        inner_text = match.group(1)
        
        # Find remix keyword within this parenthesis/bracket
        kw_match = REMIX_KW_RE.search(inner_text)
        if not kw_match:
            continue
        
        # Get text to the left of the keyword within parentheses/brackets
        remix_prefix = inner_text[:kw_match.start()].strip()
        if not remix_prefix:
            continue
        
        # Try to match against known artists (longest first)
        remix_prefix_lower = remix_prefix.lower()
        for artist, artist_lower in sorted_artists_with_lower:
            # Check if artist appears in the prefix with proper word boundaries
            idx = remix_prefix_lower.find(artist_lower)
            if idx != -1:
                # Check it's at word boundary (start or preceded by separator)
                before_ok = idx == 0 or remix_prefix_lower[idx - 1] in WORD_SEPARATORS
                # Check it's at word boundary (end or followed by separator/space)
                after_idx = idx + len(artist_lower)
                after_ok = after_idx >= len(remix_prefix_lower) or remix_prefix_lower[after_idx] in WORD_SEPARATORS
                
                if before_ok and after_ok:
                    return artist
    
    return None

class Remixer:
    """Identifies and analyses remixed tracks from Spotify streaming data.
    
    Extracts remixer names from track titles, aggregates remix statistics,
    and identifies tracks that appear to be remixes but don't contain
    identifiable remixer information. Stores intermediate results on instance
    attributes.
    
    Attributes after calling compute_matches():
      - _remix_matches: DataFrame of identified remixes with play counts
      - _occ_df: Intermediate occurrences DataFrame
      - _remixer_map: Dictionary mapping canonical remixer keys to display names
      
    Attributes after calling compute_plays():
      - _remix_plays: Summary statistics per remixer
      
    Attributes after calling compute_filtered_out():
      - _remix_filtered_out: Remixes without identifiable remixers
    """

    def __init__(self) -> None:
        """Initialise remixer analyser with empty state."""
        self._remix_matches = None
        self._remix_plays = None
        self._remix_filtered_out = None
        # Intermediate debugging state
        self._occ_df = None
        self._remixer_map = None

    def normalise_track_name(self, name: Optional[str]) -> str:
        """Normalise track name to lowercase without punctuation.
        
        :param name: Track name to normalise
        :return: Normalised track name
        """
        return normalise_track_name(name)
    
    def canonicalise_remixer(self, name: str) -> str:
        """Canonicalise remixer name for consistent grouping.
        
        :param name: Remixer name to canonicalise
        :return: Canonical remixer name
        """
        return canonicalise_remixer(name)

    def remix_plays(self, matches_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Calculate remix summary statistics per remixer.
        
        :param matches_df: DataFrame with remix matches, uses _remix_matches if None
        :return: DataFrame with remixer stats and top tracks
        """
        matches_df = self._resolve_matches_dataframe(matches_df)
        
        output_columns = self._build_output_columns()
        
        if matches_df is None or matches_df.empty:
            return pd.DataFrame(columns=output_columns)

        rows = self._build_remixer_rows(matches_df)
        remix_df = self._sort_remix_summary(rows)
        
        return remix_df
    
    def _resolve_matches_dataframe(self, matches_df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
        """Get matches DataFrame from parameter or instance attribute.
        
        :param matches_df: Provided matches DataFrame or None
        :return: Resolved matches DataFrame
        """
        if matches_df is None:
            matches_df = self._remix_matches if hasattr(self, "_remix_matches") else None
        return matches_df
    
    def _build_output_columns(self) -> list[str]:
        """Build list of output column names for remix summary.
        
        :return: List of column names
        """
        cols_base = ["remixer", "plays", "total_remixes"]
        top_cols = [f"top{i}_{t}" for i in range(1, REMIX_COLUMNS + 1) for t in ("title", "artist")]
        output_columns = cols_base + top_cols
        return output_columns
    
    def _build_remixer_rows(self, matches_df: pd.DataFrame) -> list[dict]:
        """Build summary row for each remixer.
        
        :param matches_df: DataFrame with remix matches
        :return: List of remixer summary dictionaries
        """
        rows = [self._row_for_remixer(remixer, group) for remixer, group in matches_df.groupby("remixer")]
        return rows
    
    def _sort_remix_summary(self, rows: list[dict]) -> pd.DataFrame:
        """Sort remix summary by plays, total remixes, and name.
        
        :param rows: List of remixer summary dictionaries
        :return: Sorted DataFrame
        """
        remix_df = pd.DataFrame(rows)
        sort_columns = ["plays", "total_remixes", "remixer"]
        sort_ascending = [False, False, True]
        sorted_df = remix_df.sort_values(by=sort_columns, ascending=sort_ascending).reset_index(drop=True)
        return sorted_df

    def compute_plays(self, min_plays: int = 0) -> pd.DataFrame:
        """Calculate and store remix play statistics.
        
        :param min_plays: Minimum play count to include
        :return: DataFrame with remix play statistics
        """
        matches = self._filter_matches_by_min_plays(min_plays)
        self._remix_plays = self.remix_plays(matches_df=matches)
        return self._remix_plays
    
    def _filter_matches_by_min_plays(self, min_plays: int) -> pd.DataFrame:
        """Filter remix matches to those meeting minimum play threshold.
        
        :param min_plays: Minimum play count required
        :return: Filtered matches DataFrame
        """
        matches = self._remix_matches
        if min_plays:
            matches = matches[matches["plays"] >= min_plays]
        return matches

    def _compute_top_tracks(self, group: pd.DataFrame) -> pd.DataFrame:
        """Calculate top tracks for a remixer group.
        
        :param group: DataFrame of tracks by one remixer
        :return: Top N tracks sorted by play count
        """
        grouped = group.groupby(["track_name", "artistName"], as_index=False)["plays"].sum()
        sorted_tracks = grouped.sort_values("plays", ascending=False)
        top_tracks = sorted_tracks.head(REMIX_COLUMNS).reset_index(drop=True)
        return top_tracks

    def _row_for_remixer(self, remixer: str, group: pd.DataFrame) -> dict:
        """Build summary row for single remixer.
        
        :param remixer: Remixer name
        :param group: DataFrame of all tracks by this remixer
        :return: Dictionary with remixer statistics
        """
        total_plays = int(group["plays"].sum())
        total_remixes = self._count_unique_remixes(group)
        top_tracks = self._compute_top_tracks(group)
        
        row = {"remixer": remixer, "plays": total_plays, "total_remixes": total_remixes}
        self._add_top_track_columns(row, top_tracks)
        
        return row
    
    def _count_unique_remixes(self, group: pd.DataFrame) -> int:
        """Count unique track/artist combinations in group.
        
        :param group: DataFrame of tracks
        :return: Number of unique remixes
        """
        unique_tracks = group[["track_name", "artistName"]].drop_duplicates()
        count = int(unique_tracks.shape[0])
        return count
    
    def _add_top_track_columns(self, row: dict, top_tracks: pd.DataFrame) -> None:
        """Add top track columns to summary row.
        
        :param row: Dictionary to add columns to
        :param top_tracks: DataFrame of top tracks
        """
        for i in range(REMIX_COLUMNS):
            if i < len(top_tracks):
                row[f"top{i+1}_title"] = top_tracks.loc[i, "track_name"]
                row[f"top{i+1}_artist"] = top_tracks.loc[i, "artistName"]
                row[f"top{i+1}_plays"] = int(top_tracks.loc[i, "plays"])
            else:
                row[f"top{i+1}_title"] = None
                row[f"top{i+1}_artist"] = None
                row[f"top{i+1}_plays"] = None

    def is_remix(self, track_name: Optional[str]) -> bool:
        """Check if track name contains remix keyword.
        
        :param track_name: Track name to check
        :return: True if track appears to be a remix
        """
        norm = self.normalise_track_name(track_name)
        keyword_match = self._kw_search(norm)
        return keyword_match is not None

    def extract_remixer(self, track_name: Optional[str]) -> Optional[str]:
        """Extract remixer name from track title.
        
        Tries parentheses, then brackets, then dash-separated segments
        in right-to-left order to find remixer information.
        
        :param track_name: Track name to extract from
        :return: Remixer name or None if not found
        """
        if not track_name:
            return None
        
        track_norm_dashes = self._normalise_dashes(track_name)
        
        # Try parentheses, then brackets, then dash segments (right-to-left).
        # If a found match yields nothing (e.g. only 'radio edit'), continue
        # to the next earlier match of the same type.
        remixer = self._match_parens_in(track_name)
        if remixer:
            return remixer
        
        remixer = self._match_brackets_in(track_name)
        if remixer:
            return remixer
        
        remixer = self._match_dashes_in(track_norm_dashes)
        if remixer:
            return remixer
        
        return None
    
    def _normalise_dashes(self, track_name: str) -> str:
        """Normalise various dash characters to standard hyphen.
        
        :param track_name: Track name to process
        :return: Track name with normalised dashes
        """
        normalised = re.sub(r"[–—−]", "-", track_name)
        return normalised

    def _match_parens_in(self, track_name: str) -> Optional[str]:
        """Search parenthesised segments for remixer name.
        
        :param track_name: Track name to search
        :return: Remixer name or None
        """
        matches = list(re.finditer(r"\(([^()]*?)\)", track_name))
        for m in reversed(matches):
            segment = m.group(1).strip()
            remixer = self._extract_from_inner(segment)
            if remixer:
                return remixer
        return None

    def _match_brackets_in(self, track_name: str) -> Optional[str]:
        """Search bracketed segments for remixer name.
        
        :param track_name: Track name to search
        :return: Remixer name or None
        """
        matches = list(re.finditer(r"\[([^\[\]]*?)\]", track_name))
        for m in reversed(matches):
            segment = m.group(1).strip()
            remixer = self._extract_from_inner(segment)
            if remixer:
                return remixer
        return None

    def _match_dashes_in(self, track_norm_dashes: str) -> Optional[str]:
        """Search dash-separated segments for remixer name.
        
        :param track_norm_dashes: Track name with normalised dashes
        :return: Remixer name or None
        """
        parts = self._split_by_dashes(track_norm_dashes)
        
        # iterate right-to-left, skip the title (first part on left)
        for segment in reversed(parts[1:]):
            remixer = self._extract_from_inner(segment)
            if remixer:
                return remixer
        return None
    
    def _split_by_dashes(self, track_name: str) -> list[str]:
        """Split track name by dashes with or without spaces.
        
        :param track_name: Track name to split
        :return: List of track name parts
        """
        if " - " in track_name:
            parts = [p.strip() for p in track_name.split(" - ")]
        else:
            parts = [p.strip() for p in track_name.split("-")]
        return parts

    def _left_before_kw(self, remix_block_norm: str, kw_match: re.Match) -> str:
        """Extract text before remix keyword and clean it.
        
        :param remix_block_norm: Normalised remix block text
        :param kw_match: Regex match object for keyword
        :return: Cleaned text before keyword
        """
        left = remix_block_norm[: kw_match.start()].strip()
        left = self._remove_trailing_parens(left)
        left = self._remove_trailing_punctuation(left)
        return left
    
    def _remove_trailing_parens(self, text: str) -> str:
        """Remove trailing parentheses and contents.
        
        :param text: Text to clean
        :return: Text without trailing parentheses
        """
        cleaned = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
        return cleaned
    
    def _remove_trailing_punctuation(self, text: str) -> str:
        """Remove trailing dashes, spaces, and slashes.
        
        :param text: Text to clean
        :return: Text without trailing punctuation
        """
        cleaned = re.sub(r"[\s\-–—/]+$", "", text).strip()
        return cleaned

    def _extract_from_inner(self, segment_orig: str) -> Optional[str]:
        """Extract remixer name from segment containing remix keyword.
        
        :param segment_orig: Original segment text
        :return: Extracted remixer name or None
        """
        segment = segment_orig.strip()
        segment_normalised = self.normalise_track_name(segment)
        
        keyword_match = self._kw_search(segment_normalised)
        if not keyword_match:
            return None
        
        left_part = self._left_before_kw(segment_normalised, keyword_match)
        left_part = self._strip_trailing_from_norm(left_part)
        left_part = self._remove_featuring_prefix(left_part)
        
        if not left_part:
            return None
        
        remixer = self._map_back_original(segment, left_part)
        return remixer
    
    def _remove_featuring_prefix(self, text: str) -> str:
        """Remove featuring/feat/ft prefix from text.
        
        :param text: Text to clean
        :return: Text without featuring prefix
        """
        cleaned = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", text, flags=re.IGNORECASE).strip()
        return cleaned

    def _should_split(self, remix_block: str) -> bool:
        """Check if remixer block should be split on delimiters.
        
        :param remix_block: Remixer text to check
        :return: True if should split on &/and/etc
        """
        for pattern in SINGLE_ARTIST_EXCEPTIONS.keys():
            try:
                if pattern.search(remix_block or ""):
                    return False
            except Exception:
                continue
        return True

    def _split_parts(self, remix_block: str, remixer: str) -> list[str]:
        """Split remixer block on delimiters if appropriate.
        
        :param remix_block: Remixer text to split
        :param remixer: Original remixer name
        :return: List of remixer parts
        """
        if self._should_split(remix_block):
            parts = re.split(r"\s+(?:&|and|/|vs\.? )\s+", remix_block, flags=re.IGNORECASE)
            return parts
        return [remixer]

    def _clean_part(self, part: str) -> Optional[str]:
        """Clean and normalise single remixer part.
        
        :param part: Remixer part to clean
        :return: Cleaned remixer name or None
        """
        part = part.strip()
        if not part:
            return None
        
        part_normalised = self.normalise_track_name(part)
        keyword_match = REMIX_KW_RE.search(part_normalised)
        
        left_part = self._extract_left_of_keyword(part_normalised, keyword_match)
        left_part = self._remove_trailing_parens(left_part)
        left_part = self._remove_trailing_punctuation(left_part)
        left_part = self._strip_trailing_remix_phrases(left_part)
        left_part = self._remove_featuring_prefix(left_part)
        
        return left_part or None
    
    def _extract_left_of_keyword(self, text: str, keyword_match: Optional[re.Match]) -> str:
        """Extract text before keyword or return full text.
        
        :param text: Text to extract from
        :param keyword_match: Keyword match object or None
        :return: Text before keyword or full text
        """
        if keyword_match:
            left_part = text[: keyword_match.start()].strip()
        else:
            left_part = text
        return left_part
    
    def _strip_trailing_remix_phrases(self, text: str) -> str:
        """Remove trailing remix-related phrases.
        
        :param text: Text to clean
        :return: Text without trailing remix phrases
        """
        for phrase in TRAILING_REMIX_PHRASES:
            if not phrase:
                continue
            phrase_lower = phrase.lower().strip()
            if phrase_lower and text.endswith(phrase_lower):
                text = text[: -len(phrase_lower)].rstrip()
                break
        return text

    def _occurrence_for_part(self, track_name: str, artist: str, part: str) -> Optional[dict]:
        """Create occurrence record for remixer part if valid.
        
        :param track_name: Track name
        :param artist: Artist name
        :param part: Remixer part to process
        :return: Occurrence dictionary or None
        """
        part_clean_normalised = self._clean_part(part)
        if not part_clean_normalised:
            return None
        
        part_clean = self._preserve_original_case(part, part_clean_normalised)
        part_clean = re.sub(r"\s*\($", "", part_clean)
        
        remixer_key = self.canonicalise_remixer(part_clean)
        artist_key = self.canonicalise_remixer(artist)
        
        if remixer_key == artist_key:
            return None
        
        occurrence = {
            "track_name": track_name,
            "artistName": artist,
            "remixer_key": remixer_key,
            "remixer_orig": part_clean
        }
        return occurrence
    
    def _preserve_original_case(self, original: str, normalised: str) -> str:
        """Map normalised text back to original case.
        
        :param original: Original text with mixed case
        :param normalised: Normalised lowercase text
        :return: Text with preserved original case
        """
        start_index = original.lower().find(normalised.lower())
        if start_index == -1:
            return normalised.title()
        
        preserved = original[start_index : start_index + len(normalised)].strip()
        return preserved

    def _strip_trailing_from_norm(self, remixer_norm: str) -> str:
        """Remove trailing remix phrases and radio variants.
        
        :param remixer_norm: Normalised remixer text
        :return: Cleaned remixer text
        """
        cleaned = self._strip_trailing_remix_phrases(remixer_norm)
        cleaned = self._strip_radio_variants(cleaned)
        cleaned = self._remove_trailing_punctuation(cleaned)
        cleaned = cleaned.strip()
        return cleaned
    
    def _strip_radio_variants(self, text: str) -> str:
        """Remove radio mix/edit/version variants.
        
        :param text: Text to clean
        :return: Text without radio variants
        """
        cleaned = re.sub(r"\bradio(?:[\s-]?(?:mix|remix|version|edit))?$", "", text, flags=re.IGNORECASE).strip()
        return cleaned

    def _map_back_original(self, remix_block_orig: str, remixer_norm: str) -> str:
        """Map normalised remixer back to original case from source text.
        
        :param remix_block_orig: Original remix block text
        :param remixer_norm: Normalised remixer name
        :return: Remixer name with original case
        """
        start_index = remix_block_orig.lower().find(remixer_norm.lower())
        if start_index == -1:
            return remixer_norm.title()
        
        original_case = remix_block_orig[start_index : start_index + len(remixer_norm)]
        original_case = original_case.strip()
        original_case = re.sub(r"\s*\($", "", original_case)
        return original_case

    def _kw_search(self, text: str) -> Optional[re.Match]:
        """Search for remix keyword in normalised text.
        
        Falls back to detecting 're-' prefixes like 're-shape' or 'reshape'.
        
        :param text: Normalised text to search
        :return: Match object or None
        """
        if not text:
            return None
        
        keyword_match = REMIX_KW_RE.search(text)
        if keyword_match:
            return keyword_match
        
        # catch 're-shape' or 'reshape' variants where REMIX_KW_RE intentionally
        # avoids matching a keyword followed by word/hyphen; accept 're-' here
        re_prefix_match = re.search(r"\bre[-\s]?[a-z0-9]+", text)
        return re_prefix_match

    def is_generic_remixer(self, name: str) -> bool:
        """Check if remixer name is a generic remix phrase.
        
        :param name: Remixer name to check
        :return: True if name is generic phrase like 'remix' or 'mix'
        """
        if not name:
            return False
        
        lowercase_phrases = [phrase.lower() for phrase in TRAILING_REMIX_PHRASES]
        is_generic = name.lower() in lowercase_phrases
        return is_generic

    def is_year_remixer(self, name: str) -> bool:
        """Check if remixer name is just a year.
        
        :param name: Remixer name to check
        :return: True if name is a year between 1900-2200
        """
        if not name:
            return False
        try:
            year = int(name)
            is_valid_year = 1900 <= year <= 2200
            return is_valid_year
        except ValueError:
            return False

    def get_remixer(self, track_name: Optional[str]) -> Optional[str]:
        """Extract valid remixer name from track title.
        
        Returns None if track is not a remix, remixer cannot be extracted,
        or remixer is generic/radio/year.
        
        :param track_name: Track name to extract from
        :return: Valid remixer name or None
        """
        if not self.is_remix(track_name):
            return None
        
        remixer = self.extract_remixer(track_name)
        
        if not remixer or self.is_generic_remixer(remixer):
            return None
        
        if self._is_radio_variant(remixer):
            return None
        
        if self.is_year_remixer(remixer):
            return None
        
        return remixer
    
    def _is_radio_variant(self, remixer: str) -> bool:
        """Check if remixer is a radio mix/edit/version variant.
        
        :param remixer: Remixer name to check
        :return: True if remixer is radio variant
        """
        is_radio = re.match(r"^\s*radio(?:[\s-]?(?:mix|edit|version))?\s*$", remixer, flags=re.IGNORECASE)
        return is_radio is not None
    
    def compute_matches(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify and aggregate all remix occurrences.
        
        :param df: DataFrame with trackName and artistName columns
        :return: DataFrame with remix matches and play counts
        """
        occurrences = self._gather_occurrences(df)
        
        if not occurrences:
            self._initialise_empty_matches()
            return self._remix_matches

        self._finalise_matches_from_occurrences(occurrences)
        return self._remix_matches
    
    def _initialise_empty_matches(self) -> None:
        """Initialise empty match DataFrames when no occurrences found."""
        self._occ_df = pd.DataFrame()
        match_columns = ["track_name", "artistName", "remixer", "plays"]
        self._remix_matches = pd.DataFrame(columns=match_columns)

    def _gather_occurrences(self, df: pd.DataFrame) -> list[dict]:
        """Gather all remixer occurrences from DataFrame tracks.
        
        :param df: DataFrame with trackName and artistName columns
        :return: List of occurrence dictionaries
        """
        occurrences = []
        
        for track_name, artist in zip(df["trackName"], df["artistName"]):
            track_occurrences = self._extract_track_occurrences(track_name, artist)
            occurrences.extend(track_occurrences)
        
        return occurrences
    
    def _extract_track_occurrences(self, track_name: str, artist: str) -> list[dict]:
        """Extract all remixer occurrences from single track.
        
        :param track_name: Track name to extract from
        :param artist: Artist name
        :return: List of occurrences for this track
        """
        remixer = self.get_remixer(track_name)
        if not remixer:
            return []
        
        parts = self._split_parts(remixer, remixer)
        
        if len(parts) > 1:
            occurrences = self._process_multiple_parts(track_name, artist, parts)
        else:
            occurrences = self._process_single_part(track_name, artist, remixer)
        
        return occurrences
    
    def _process_multiple_parts(self, track_name: str, artist: str, parts: list[str]) -> list[dict]:
        """Process multiple remixer parts from split.
        
        :param track_name: Track name
        :param artist: Artist name
        :param parts: List of remixer parts
        :return: List of valid occurrences
        """
        occurrences = []
        for part in parts:
            occurrence = self._occurrence_for_part(track_name, artist, part)
            if occurrence:
                occurrences.append(occurrence)
        return occurrences
    
    def _process_single_part(self, track_name: str, artist: str, remixer: str) -> list[dict]:
        """Process single remixer part.
        
        :param track_name: Track name
        :param artist: Artist name
        :param remixer: Remixer name
        :return: List with single occurrence or empty list
        """
        occurrence = self._occurrence_for_part(track_name, artist, remixer)
        if occurrence:
            return [occurrence]
        return []

    def _finalise_matches_from_occurrences(self, occurrences: list[dict]) -> None:
        """Convert occurrences to final matches DataFrame.
        
        :param occurrences: List of occurrence dictionaries
        """
        occ_df = pd.DataFrame(occurrences)
        self._occ_df = occ_df

        remixer_map = self._build_remixer_map(occ_df)
        self._remixer_map = remixer_map
        
        occ_df["remixer"] = occ_df["remixer_key"].map(remixer_map)
        
        matches_df = self._aggregate_matches(occ_df)
        self._remix_matches = matches_df
    
    def _build_remixer_map(self, occ_df: pd.DataFrame) -> dict[str, str]:
        """Build mapping from remixer keys to most common display name.
        
        :param occ_df: Occurrences DataFrame
        :return: Dictionary mapping keys to display names
        """
        grouped = occ_df.groupby("remixer_key")["remixer_orig"]
        remixer_map = grouped.agg(lambda s: s.value_counts().index[0]).to_dict()
        return remixer_map
    
    def _aggregate_matches(self, occ_df: pd.DataFrame) -> pd.DataFrame:
        """Aggregate occurrences into match counts.
        
        :param occ_df: Occurrences DataFrame with remixer names
        :return: Aggregated matches DataFrame
        """
        group_columns = ["track_name", "artistName", "remixer"]
        grouped = occ_df.groupby(group_columns, as_index=False).size()
        renamed = grouped.rename(columns={"size": "plays"})
        sorted_matches = renamed.sort_values("plays", ascending=False).reset_index(drop=True)
        return sorted_matches

    def compute_filtered_out(self, df: pd.DataFrame) -> pd.DataFrame:
        """Identify remixes without valid remixer names.
        
        :param df: DataFrame with trackName and artistName columns
        :return: DataFrame of filtered-out remixes with play counts
        """
        rows = self._gather_filtered_rows(df)
        
        if not rows:
            filter_columns = ["track_name", "artistName", "plays"]
            self._remix_filtered_out = pd.DataFrame(columns=filter_columns)
            return self._remix_filtered_out
        
        filtered_df = self._aggregate_filtered_rows(rows)
        self._remix_filtered_out = filtered_df
        return filtered_df
    
    def _aggregate_filtered_rows(self, rows: list[dict]) -> pd.DataFrame:
        """Aggregate filtered rows into play counts.
        
        :param rows: List of filtered row dictionaries
        :return: Aggregated DataFrame sorted by plays
        """
        df = pd.DataFrame(rows)
        grouped = df.groupby(["track_name", "artistName"], as_index=False).size()
        renamed = grouped.rename(columns={"size": "plays"})
        sorted_df = renamed.sort_values("plays", ascending=False).reset_index(drop=True)
        return sorted_df

    def _gather_filtered_rows(self, df: pd.DataFrame) -> list[dict]:
        """Gather tracks that are remixes but have no valid remixer.
        
        :param df: DataFrame with trackName and artistName columns
        :return: List of filtered row dictionaries
        """
        rows = []
        for track_name, artist in zip(df["trackName"], df["artistName"]):
            if self._is_remix_without_remixer(track_name):
                rows.append({"track_name": track_name, "artistName": artist})
        return rows
    
    def _is_remix_without_remixer(self, track_name: str) -> bool:
        """Check if track is remix but lacks identifiable remixer.
        
        :param track_name: Track name to check
        :return: True if remix without valid remixer
        """
        is_remix = self.is_remix(track_name)
        has_remixer = self.get_remixer(track_name) is not None
        return is_remix and not has_remixer
