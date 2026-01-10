import re

from typing import Optional, List

import pandas as pd

from src.constants import REMIX_KEYWORDS, REMIX_COLUMNS, TRAILING_REMIX_PHRASES, SINGLE_ARTIST_EXCEPTIONS
from src import text_utils
from src.text_utils import canonicalize_remixer

# ============================================================
# Constants
# ============================================================

# Patterns to extract remixer substring (includes remix keyword)
# Build these automatically from REMIX_KEYWORDS so adding new keywords
# is reflected here without manual edits. Sort keywords longest→shortest to
_escaped_keywords = [re.escape(k) for k in sorted(REMIX_KEYWORDS, key=len, reverse=True)]
_kw_pattern = "|".join(_escaped_keywords)
# (extraction patterns previously defined here were unused; logic lives
# inside the Remixer methods)

# Compile remix keyword regex for leftmost match.
# Use custom boundary: ensure the keyword is not immediately followed by
# a word character or hyphen (so we don't match 'dub' inside 'dub-a-holics').
REMIX_KW_RE = re.compile(rf"(?<!\w)(?:{_kw_pattern})(?![\w-])", re.IGNORECASE)


# ============================================================
# Helpers
# ============================================================


class Remixer:
    """Stateful remixer helper that stores matches and summaries on `self._*`.

    Usage:
        r = Remixer()
        r.compute_from_df(df)
        # access r._remix_matches, r._remix_plays, r._remix_filtered_out
    """

    def __init__(self):
        self._remix_matches = None
        self._remix_plays = None
        self._remix_filtered_out = None
        # Intermediate debugging state
        self._occ_df = None
        self._remixer_map = None

    def normalize_track_name(self, name: Optional[str]) -> str:
        """Delegate to src.text_utils.normalize_track_name and preserve debug state."""
        self._last_input = name
        s = text_utils.normalize_track_name(name)
        self._last_normalized = s
        return s
    
    def canonicalize_remixer(self, name: str) -> str:
        """Delegate to src.text_utils.canonicalize_remixer."""
        return canonicalize_remixer(name)

    def compute_from_df(self, df):
        self.compute_matches(df)
        self.compute_filtered_out(df)
        return self

    def remix_plays(self, matches_df: Optional[pd.DataFrame] = None) -> pd.DataFrame:
        """Return remix summary per remixer from a matches DataFrame.

        Uses `self._remix_matches` when `matches_df` is None. Produces columns:
        - `remixer`, `plays`, `total_remixes`, and `top{1..N}_title/artist` where N
          is `REMIX_COLUMNS` from `src.constants`.
        """
        if matches_df is None:
            matches_df = self._remix_matches if hasattr(self, "_remix_matches") else None

        cols_base = ["remixer", "plays", "total_remixes"]
        top_cols = [f"top{i}_{t}" for i in range(1, REMIX_COLUMNS + 1) for t in ("title", "artist")]
        out_cols = cols_base + top_cols

        if matches_df is None or matches_df.empty:
            return pd.DataFrame(columns=out_cols)

        rows = [self._row_for_remixer(remixer, group) for remixer, group in matches_df.groupby("remixer")]

        remix_df = pd.DataFrame(rows)
        remix_df = remix_df.sort_values(by=["plays", "total_remixes", "remixer"], ascending=[False, False, True]).reset_index(drop=True)
        return remix_df

    def compute_plays(self, min_plays=0):
        if self._remix_matches is None:
            raise RuntimeError("Call compute_from_df() first")
        matches = self._remix_matches
        if min_plays:
            matches = matches[matches["plays"] >= min_plays]
        self._remix_plays = self.remix_plays(matches_df=matches)
        return self._remix_plays

    def _compute_top_tracks(self, group: pd.DataFrame) -> pd.DataFrame:
        return (
            group.groupby(["track_name", "artistName"], as_index=False)["plays"]
            .sum()
            .sort_values("plays", ascending=False)
            .head(REMIX_COLUMNS)
            .reset_index(drop=True)
        )

    def _row_for_remixer(self, remixer: str, group: pd.DataFrame) -> dict:
        total_plays = int(group["plays"].sum())
        total_remixes = int(group[["track_name", "artistName"]].drop_duplicates().shape[0])
        top_tracks = self._compute_top_tracks(group)
        row = {"remixer": remixer, "plays": total_plays, "total_remixes": total_remixes}
        for i in range(REMIX_COLUMNS):
            row[f"top{i+1}_title"] = top_tracks.loc[i, "track_name"] if i < len(top_tracks) else None
            row[f"top{i+1}_artist"] = top_tracks.loc[i, "artistName"] if i < len(top_tracks) else None
        return row

    def is_remix(self, track_name: Optional[str]) -> bool:
        norm = self.normalize_track_name(track_name)
        return self._kw_search(norm) is not None

    def extract_remixer(self, track_name: Optional[str]) -> Optional[str]:
        if not track_name:
            return None
        self._last_input = track_name
        track_norm_dashes = re.sub(r"[–—−]", "-", track_name)

        remix_block_orig = self._find_remix_block_orig(track_norm_dashes)
        if remix_block_orig is None:
            return None

        # primary extraction from the found remix block
        out = self._extract_from_block(remix_block_orig)
        if out:
            return out

        # fallback: if the dash block yields nothing (e.g. only "Radio Edit"),
        # re-check parentheses/brackets in the full title
        return self._extract_from_paren_or_bracket_fallback(track_name)

    def _extract_from_block(self, remix_block_orig: str) -> Optional[str]:
        """Extract remixer from a remix block (dash/paren/bracket segment).

        Returns the mapped original remixer string or None.
        """
        # If the remix block contains a parenthetical or bracketed segment,
        # prefer extracting from inside it (common: "... (Charlmes Remix)").
        paren_match = re.search(r"\(([^()]*?)\)", remix_block_orig)
        if paren_match:
            pm = paren_match.group(1).strip()
            pm_norm = self.normalize_track_name(pm)
            m = self._kw_search(pm_norm)
            if m:
                left = self._left_before_kw(pm_norm, m)
                left = self._strip_trailing_from_norm(left)
                left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
                if left:
                    return self._map_back_original(pm, left)

        bracket_match = re.search(r"\[([^\[\]]*?)\]", remix_block_orig)
        if bracket_match:
            bm = bracket_match.group(1).strip()
            bm_norm = self.normalize_track_name(bm)
            m2 = self._kw_search(bm_norm)
            if m2:
                left = self._left_before_kw(bm_norm, m2)
                left = self._strip_trailing_from_norm(left)
                left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
                if left:
                    return self._map_back_original(bm, left)

        # Fallback: operate on the whole block when no inner paren/bracket remix found
        remix_block_norm = self.normalize_track_name(remix_block_orig)
        kw_match = self._kw_search(remix_block_norm)
        if not kw_match:
            return None
        remixer_norm = self._left_before_kw(remix_block_norm, kw_match)
        remixer_norm = self._strip_trailing_from_norm(remixer_norm)
        remixer_norm = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", remixer_norm, flags=re.IGNORECASE).strip()
        if not remixer_norm:
            return None
        return self._map_back_original(remix_block_orig, remixer_norm)

    def _extract_from_paren_or_bracket_fallback(self, track_name: str) -> Optional[str]:
        """Search parentheses then brackets in the full title for a remixer."""
        paren_match_full = re.search(r"\(([^()]*?)\)", track_name)
        if paren_match_full:
            pm = paren_match_full.group(1).strip()
            pm_norm = self.normalize_track_name(pm)
            m2 = self._kw_search(pm_norm)
            if m2:
                left = self._left_before_kw(pm_norm, m2)
                left = self._strip_trailing_from_norm(left)
                left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
                if left:
                    return self._map_back_original(pm, left)

            bracket_match_full = re.search(r"\[([^\[\]]*?)\]", track_name)
            if bracket_match_full:
                bm = bracket_match_full.group(1).strip()
                bm_norm = self.normalize_track_name(bm)
                m3 = self._kw_search(bm_norm)
                if m3:
                    left = self._left_before_kw(bm_norm, m3)
                    left = self._strip_trailing_from_norm(left)
                    left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
                    if left:
                        return self._map_back_original(bm, left)
        return None

    def _find_remix_block_orig(self, track_norm_dashes: str) -> Optional[str]:
        if " - " in track_norm_dashes:
            idx = track_norm_dashes.rfind(" - ")
            return track_norm_dashes[idx + 3 :].strip()
        paren_match = re.search(r"\(([^()]*?)\)\s*$", track_norm_dashes)
        if paren_match and REMIX_KW_RE.search(self.normalize_track_name(paren_match.group(1))):
            return paren_match.group(1).strip()
        bracket_match = re.search(r"\[([^\[\]]*?)\]\s*$", track_norm_dashes)
        if bracket_match and REMIX_KW_RE.search(self.normalize_track_name(bracket_match.group(1))):
            return bracket_match.group(1).strip()
        dash_positions = [m.start() for m in re.finditer(r"-", track_norm_dashes)]
        for pos in reversed(dash_positions):
            candidate = track_norm_dashes[pos + 1 :].strip()
            if REMIX_KW_RE.search(self.normalize_track_name(candidate)):
                return candidate
        return None

    def _left_before_kw(self, remix_block_norm: str, kw_match: re.Match) -> str:
        left = remix_block_norm[: kw_match.start()].strip()
        left = re.sub(r"\s*\([^)]*\)\s*$", "", left).strip()
        left = re.sub(r"[\s\-–—/]+$", "", left).strip()
        return left

    # --- small helpers extracted to keep methods short ---
    def _extract_from_inner(self, segment_orig: str) -> Optional[str]:
        seg = segment_orig.strip()
        seg_norm = self.normalize_track_name(seg)
        m = self._kw_search(seg_norm)
        if not m:
            return None
        left = self._left_before_kw(seg_norm, m)
        left = self._strip_trailing_from_norm(left)
        left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
        return self._map_back_original(seg, left) if left else None

    def _should_split(self, remix_block: str) -> bool:
        for pat in SINGLE_ARTIST_EXCEPTIONS.keys():
            try:
                if pat.search(remix_block or ""):
                    return False
            except Exception:
                continue
        return True

    def _split_parts(self, remix_block: str, remixer: str) -> List[str]:
        if self._should_split(remix_block):
            return re.split(r"\s+(?:&|and|/|vs\.? )\s+", remix_block, flags=re.IGNORECASE)
        return [remixer]

    def _clean_part(self, p: str) -> Optional[str]:
        p = p.strip()
        if not p:
            return None
        p_norm = self.normalize_track_name(p)
        kw = REMIX_KW_RE.search(p_norm)
        left = p_norm[: kw.start()].strip() if kw else p_norm
        left = re.sub(r"\s*\([^)]*\)\s*$", "", left).strip()
        left = re.sub(r"[\s\-–—/]+$", "", left).strip()
        for phrase in TRAILING_REMIX_PHRASES:
            if not phrase:
                continue
            ph = phrase.lower().strip()
            if ph and left.endswith(ph):
                left = left[: -len(ph)].rstrip()
                break
        left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", left, flags=re.IGNORECASE).strip()
        return left or None

    def _occurrence_for_part(self, track_name: str, artist: str, p: str) -> Optional[dict]:
        p_clean_norm = self._clean_part(p)
        if not p_clean_norm:
            return None
        start_idx = p.lower().find(p_clean_norm.lower())
        p_clean = p_clean_norm.title() if start_idx == -1 else p[start_idx : start_idx + len(p_clean_norm)].strip()
        p_clean = re.sub(r"\s*\($", "", p_clean)
        key = self.canonicalize_remixer(p_clean)
        artist_key = self.canonicalize_remixer(artist)
        if key == artist_key:
            return None
        return {"track_name": track_name, "artistName": artist, "remixer_key": key, "remixer_orig": p_clean}

    def _strip_trailing_from_norm(self, remixer_norm: str) -> str:
        rem_norm_temp = remixer_norm
        for phrase in TRAILING_REMIX_PHRASES:
            if not phrase:
                continue
            ph = phrase.lower().strip()
            if ph and rem_norm_temp.endswith(ph):
                rem_norm_temp = rem_norm_temp[: -len(ph)].rstrip()
                break
        # also strip common 'radio' variants that may not be in TRAILING_REMIX_PHRASES
        rem_norm_temp = re.sub(r"\bradio(?:[\s-]?(?:mix|remix|version|edit))?$", "", rem_norm_temp, flags=re.IGNORECASE).strip()
        rem_norm_temp = re.sub(r"[\s\-–—/]+$", "", rem_norm_temp).strip()
        return rem_norm_temp.strip()

    def _map_back_original(self, remix_block_orig: str, remixer_norm: str) -> str:
        start_idx = remix_block_orig.lower().find(remixer_norm.lower())
        if start_idx == -1:
            return remixer_norm.title()
        p = remix_block_orig[start_idx : start_idx + len(remixer_norm)]
        p = p.strip()
        p = re.sub(r"\s*\($", "", p)
        return p

    def _kw_search(self, text: str) -> Optional[re.Match]:
        """Search for remix keyword in normalized text, including 're-' variants.

        Falls back to detecting 're-' prefixes like 're-shape' or 'reshape'.
        """
        if not text:
            return None
        m = REMIX_KW_RE.search(text)
        if m:
            return m
        # catch 're-shape' or 'reshape' variants where REMIX_KW_RE intentionally
        # avoids matching a keyword followed by word/hyphen; accept 're-' here
        return re.search(r"\bre[-\s]?[a-z0-9]+", text)

    def is_generic_remixer(self, name: str) -> bool:
        if not name:
            return False
        return name.lower() in [p.lower() for p in TRAILING_REMIX_PHRASES]

    def is_year_remixer(self, name: str) -> bool:
        if not name:
            return False
        try:
            year = int(name)
            return 1900 <= year <= 2200
        except ValueError:
            return False

    def get_remixer(self, track_name: Optional[str]) -> Optional[str]:
        if not self.is_remix(track_name):
            return None
        remixer = self.extract_remixer(track_name)
        if not remixer or self.is_generic_remixer(remixer):
            return None
        # Treat radio mix/edit/version as generic (not a remixer)
        if re.match(r"^\s*radio(?:[\s-]?(?:mix|edit|version))?\s*$", remixer, flags=re.IGNORECASE):
            return None
        if self.is_year_remixer(remixer):
            return None
        return remixer
    
    def compute_matches(self, df: pd.DataFrame) -> pd.DataFrame:
        occurrences = []

        # use class-level helpers: _split_parts, _occurrence_for_part

        for track_name, artist in zip(df["trackName"], df["artistName"]):
            remixer = self.get_remixer(track_name)
            if not remixer:
                continue
            remix_block_for_split = remixer
            parts = self._split_parts(remix_block_for_split, remixer)
            if len(parts) > 1:
                for p in parts:
                    occ = self._occurrence_for_part(track_name, artist, p)
                    if occ:
                        occurrences.append(occ)
            else:
                occ = self._occurrence_for_part(track_name, artist, remixer)
                if occ:
                    occurrences.append(occ)

        if not occurrences:
            self._occ_df = pd.DataFrame()
            self._remix_matches = pd.DataFrame(columns=["track_name", "artistName", "remixer", "plays"])
            return self._remix_matches

        occ_df = pd.DataFrame(occurrences)
        self._occ_df = occ_df

        remixer_map = (
            occ_df.groupby("remixer_key")["remixer_orig"].agg(lambda s: s.value_counts().index[0]).to_dict()
        )
        self._remixer_map = remixer_map
        occ_df["remixer"] = occ_df["remixer_key"].map(remixer_map)

        self._remix_matches = (
            occ_df.groupby(["track_name", "artistName", "remixer"], as_index=False)
            .size()
            .rename(columns={"size": "plays"})
            .sort_values("plays", ascending=False)
            .reset_index(drop=True)
        )
        return self._remix_matches

    def remix_filtered_out(self, df: pd.DataFrame) -> pd.DataFrame:
        rows = []

        for track_name, artist in zip(df["trackName"], df["artistName"]):
            if self.is_remix(track_name) and self.get_remixer(track_name) is None:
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

    def compute_filtered_out(self, df: pd.DataFrame) -> pd.DataFrame:
        rows = []
        for track_name, artist in zip(df["trackName"], df["artistName"]):
            if self.is_remix(track_name) and self.get_remixer(track_name) is None:
                rows.append({"track_name": track_name, "artistName": artist})
        if not rows:
            self._remix_filtered_out = pd.DataFrame(columns=["track_name", "artistName", "plays"])
            return self._remix_filtered_out
        filtered_df = (
            pd.DataFrame(rows)
            .groupby(["track_name", "artistName"], as_index=False)
            .size()
            .rename(columns={"size": "plays"})
            .sort_values("plays", ascending=False)
            .reset_index(drop=True)
        )
        self._remix_filtered_out = filtered_df
        return filtered_df

