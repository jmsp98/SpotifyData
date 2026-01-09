import re
import unicodedata

from typing import Optional

import pandas as pd

from src.constants import REMIX_COLUMNS, REMIX_KEYWORDS, TRAILING_PHRASES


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

# Known single-artist phrases that contain separators and should NOT be split.
# Map compiled regex -> replacement (preserve casing/accents where appropriate).
SINGLE_ARTIST_EXCEPTIONS = {
    re.compile(r"\bbump\s*[&]\s*flex\b", flags=re.IGNORECASE): "Bump 'N' Flex",
}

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
        self._last_input = None
        self._last_normalized = None
        self._last_remix_block = None
        self._last_remixer_norm = None
        self._occ_df = None
        self._remixer_map = None

    def compute_from_df(self, df):
        self.compute_matches(df)
        self.compute_filtered_out(df)
        return self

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

        remix_df = pd.DataFrame(rows)
        # Sort by plays desc, then total_remixes desc, then remixer asc
        remix_df = remix_df.sort_values(
            by=["plays", "total_remixes", "remixer"],
            ascending=[False, False, True],
        ).reset_index(drop=True)

        return remix_df

    def compute_plays(self, min_plays=0):
        if self._remix_matches is None:
            raise RuntimeError("Call compute_from_df() first")
        matches = self._remix_matches
        if min_plays:
            matches = matches[matches["plays"] >= min_plays]
        self._remix_plays = self.remix_plays(matches_df=matches)
        return self._remix_plays

    def apply_single_artist_exceptions(self, s: str) -> str:
        if not s:
            return s
        out = s
        for pat, repl in SINGLE_ARTIST_EXCEPTIONS.items():
            out = pat.sub(repl, out)
        return out

    def normalize_track_name(self, name: Optional[str]) -> str:
        self._last_input = name
        if not name:
            self._last_normalized = ""
            return ""
        s = unicodedata.normalize("NFKD", name)
        s = self.apply_single_artist_exceptions(s)
        s = s.replace("\u2019", "'")
        s = s.replace("\u2018", "'")
        s = s.replace("\u201B", "'")
        s = s.replace("\u201C", '"')
        s = s.replace("\u201D", '"')
        s = s.replace("''", '"')
        special_map = {
            '\u00D8': 'O',
            '\u00F8': 'o',
            '\u00D6': 'Oe',
            '\u00F6': 'oe',
            '\u00C5': 'A',
            '\u00E5': 'a',
        }
        for k, v in special_map.items():
            s = s.replace(k, v)
        s = s.encode("ascii", "ignore").decode()
        s = s.lower()
        s = re.sub(r"\s+", " ", s).strip()
        # collapse 'radio edit' and 'radio-edit' variants to 'edit'
        s = re.sub(r"\bradio[\s-]?edit\b", "edit", s, flags=re.IGNORECASE)
        self._last_normalized = s
        return s

    def is_remix(self, track_name: Optional[str]) -> bool:
        return any(keyword in self.normalize_track_name(track_name) for keyword in REMIX_KEYWORDS)

    def extract_remixer(self, track_name: Optional[str]) -> Optional[str]:
        if not track_name:
            return None
        self._last_input = track_name
        track_norm_dashes = re.sub(r"[–—−]", "-", track_name)

        # Prefer a dash that is separated by spaces on both sides (" - ")
        if " - " in track_norm_dashes:
            idx = track_norm_dashes.rfind(" - ")
            remix_block_orig = track_norm_dashes[idx + 3 :].strip()
        else:
            remix_block_orig = None
            paren_match = re.search(r"\(([^()]*?)\)\s*$", track_norm_dashes)
            if paren_match and REMIX_KW_RE.search(self.normalize_track_name(paren_match.group(1))):
                remix_block_orig = paren_match.group(1).strip()

            if remix_block_orig is None:
                bracket_match = re.search(r"\[([^\[\]]*?)\]\s*$", track_norm_dashes)
                if bracket_match and REMIX_KW_RE.search(self.normalize_track_name(bracket_match.group(1))):
                    remix_block_orig = bracket_match.group(1).strip()

            if remix_block_orig is None:
                dash_positions = [m.start() for m in re.finditer(r"-", track_norm_dashes)]
                for pos in reversed(dash_positions):
                    candidate = track_norm_dashes[pos + 1 :].strip()
                    if REMIX_KW_RE.search(self.normalize_track_name(candidate)):
                        remix_block_orig = candidate
                        break

            if remix_block_orig is None:
                return None

        self._last_remix_block = remix_block_orig
        remix_block_norm = self.normalize_track_name(remix_block_orig)

        kw_match = REMIX_KW_RE.search(remix_block_norm)
        if not kw_match:
            return None

        remixer_norm = remix_block_norm[:kw_match.start()].strip()
        remixer_norm = re.sub(r"\s*\([^)]*\)\s*$", "", remixer_norm).strip()
        remixer_norm = re.sub(r"[\s\-–—/]+$", "", remixer_norm).strip()

        rem_norm_temp = remixer_norm
        for phrase in TRAILING_REMIX_PHRASES:
            if not phrase:
                continue
            ph = phrase.lower().strip()
            if ph and rem_norm_temp.endswith(ph):
                rem_norm_temp = rem_norm_temp[: -len(ph)].rstrip()
                break
        remixer_norm = rem_norm_temp.strip()

        remixer_norm = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", remixer_norm, flags=re.IGNORECASE).strip()
        if not remixer_norm:
            return None

        self._last_remixer_norm = remixer_norm
        start_idx = remix_block_orig.lower().find(remixer_norm.lower())
        if start_idx == -1:
            return remixer_norm.title()
        remixer_orig = remix_block_orig[start_idx:start_idx + len(remixer_norm)]
        rem_final = remixer_orig.strip()
        rem_final = re.sub(r"\s*\($", "", rem_final)
        return rem_final if rem_final else remixer_norm.title()

    def canonicalize_remixer(self, name: str) -> str:
        if not name:
            return ""
        s = unicodedata.normalize("NFKD", name)
        s = s.replace("\u2019", "'").replace("\u2018", "'")
        s = s.replace("\u201C", '"').replace("\u201D", '"')
        s = s.replace("\u00D8", "O").replace("\u00F8", "o")
        s = s.replace("\u00D6", "Oe").replace("\u00F6", "oe")
        s = s.replace("\u00C5", "A").replace("\u00E5", "a")
        s = s.encode("ascii", "ignore").decode().lower()
        s = re.sub(r"[^\w\s-]", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s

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
        for track_name, artist in zip(df["trackName"], df["artistName"]):
            remixer = self.get_remixer(track_name)
            if remixer:
                # If the remixer string contains multiple artists separated by
                # common separators (e.g. "A & B", "A and B", "A / B"), split
                # into multiple occurrences so each remixer is attributed separately.
                # Use the original remix block (preserve accents)
                remix_block_for_split = (self._last_remix_block or remixer)
                # If the whole remix block matches a single-artist exception, don't split.
                do_split = True
                for pat in SINGLE_ARTIST_EXCEPTIONS.keys():
                    try:
                        if pat.search(remix_block_for_split or ""):
                            do_split = False
                            break
                    except Exception:
                        continue

                parts = [remixer]
                if do_split:
                    parts = re.split(r"\s+(?:&|and|/|vs\.? )\s+", remix_block_for_split, flags=re.IGNORECASE)

                if len(parts) > 1:
                    artist_key = self.canonicalize_remixer(artist)
                    for p in parts:
                        p = p.strip()
                        if not p:
                            continue
                        # Remove any remix keyword and trailing fragments from this part
                        p_norm = self.normalize_track_name(p)
                        kw = REMIX_KW_RE.search(p_norm)
                        if kw:
                            p_norm_left = p_norm[: kw.start()].strip()
                        else:
                            p_norm_left = p_norm

                        p_norm_left = re.sub(r"\s*\([^)]*\)\s*$", "", p_norm_left).strip()
                        p_norm_left = re.sub(r"[\s\-–—/]+$", "", p_norm_left).strip()
                        for phrase in TRAILING_REMIX_PHRASES:
                            if not phrase:
                                continue
                            ph = phrase.lower().strip()
                            if ph and p_norm_left.endswith(ph):
                                p_norm_left = p_norm_left[: -len(ph)].rstrip()
                                break
                        p_norm_left = re.sub(r"^(feat\.?|ft\.?|featuring)\s+", "", p_norm_left, flags=re.IGNORECASE).strip()
                        if not p_norm_left:
                            continue

                        # Map back to original formatting from the part text
                        start_idx = p.lower().find(p_norm_left.lower())
                        if start_idx == -1:
                            p_clean = p_norm_left.title()
                        else:
                            p_clean = p[start_idx : start_idx + len(p_norm_left)].strip()
                            p_clean = re.sub(r"\s*\($", "", p_clean)

                        key = self.canonicalize_remixer(p_clean)
                        # Skip if remixer equals the track's artist (self-remix)
                        if key == artist_key:
                            continue
                        occurrences.append({
                            "track_name": track_name,
                            "artistName": artist,
                            "remixer_key": key,
                            "remixer_orig": p_clean,
                        })
                else:
                    artist_key = self.canonicalize_remixer(artist)
                    key = self.canonicalize_remixer(remixer)
                    if key != artist_key:
                        occurrences.append({
                            "track_name": track_name,
                            "artistName": artist,
                            "remixer_key": key,
                            "remixer_orig": remixer,
                        })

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

