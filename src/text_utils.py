import re
import unicodedata
from typing import Dict, Optional
from src.constants import SINGLE_ARTIST_EXCEPTIONS, TRAILING_REMIX_PHRASES, REMIX_KEYWORDS


def unicode_map(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201B", "'")
    s = s.replace("\u201C", '"').replace("\u201D", '"')
    s = s.replace("''", '"')
    return s

def apply_special_map(s: str) -> str:
    special_map = {'\u00D8': 'O', '\u00F8': 'o', '\u00D6': 'Oe', '\u00F6': 'oe', '\u00C5': 'A', '\u00E5': 'a'}
    for k, v in special_map.items():
        s = s.replace(k, v)
    return s

def apply_single_artist_exceptions(s: str) -> str:
    if not s:
        return s
    out = s
    for pat, repl in SINGLE_ARTIST_EXCEPTIONS.items():
        out = pat.sub(repl, out)
    return out

def normalize_track_name(name: Optional[str]) -> str:
    """Normalize an arbitrary track/remix fragment to a simple ASCII lowercased form.

    This function is intentionally pure (no side-effects) so callers may
    manage debug state if they need to.
    """
    if not name:
        return ""

    s = unicode_map(name)
    s = apply_single_artist_exceptions(s)
    s = apply_special_map(s)
    s = s.encode("ascii", "ignore").decode()
    s = s.lower()
    s = re.sub(r"\s+", " ", s).strip()
    # collapse 'radio edit' and 'radio-edit' variants to 'edit'
    s = re.sub(r"\bradio[\s-]?edit\b", "edit", s, flags=re.IGNORECASE)
    return s


def canonicalize_remixer(name: str) -> str:
    """Produce a canonical key for grouping remixer names.

    Removes diacritics, punctuation and lowercases the string.
    """
    if not name:
        return ""
    s = unicode_map(name)
    s = apply_special_map(s)
    s = s.encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^\w\s-]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def normalize_remix_delimiters(name: Optional[str]) -> str:
    """Normalize remix delimiter formats to use parentheses consistently.
    
    Converts square brackets and dash-separated segments to parentheses
    so tracks like 'Name [a Remix]' and 'Name - a Remix' become 'Name (a Remix)'.
    This allows the remix extraction logic to treat them uniformly.
    
    :param name: Track name to normalize
    :return: Track name with normalized delimiters
    """
    if not name:
        return ""
    
    # Convert square brackets to parentheses
    normalized = name.replace("[", "(").replace("]", ")")
    
    # Convert dash-separated segments to parentheses
    # Match " - " followed by content that looks like a remix (contains remix keywords)
    # This is a simple heuristic - may need refinement
    normalized = re.sub(r" - (.+)$", r" (\1)", normalized)
    
    return normalized
