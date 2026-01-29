import re
import unicodedata
from typing import Optional
from src.constants import SINGLE_ARTIST_EXCEPTIONS


def extract_remix_artist(track_name: str) -> str:
    """Extract remix artist name from track title.
    
    Returns empty string if track is not a remix, remixer cannot be extracted,
    or remixer is generic/radio/year.
    
    :param track_name: Track name to extract from
    :return: Remix artist name or empty string
    """
    if not track_name:
        return ""
    
    # Import here to avoid circular dependency
    from src.remix import Remixer
    
    remixer = Remixer()
    remix_artist = remixer.get_remixer(track_name)
    
    return remix_artist or ""


def remove_remaster_parentheses(track_name: str) -> str:
    """Remove parentheses or brackets containing remaster/remastered from track names.
    
    Example: "Bitter Sweet Symphony (Remastered 2016)" -> "Bitter Sweet Symphony"
    
    :param track_name: Original track name
    :return: Track name with remaster parentheses removed
    """
    if not track_name:
        return track_name
    
    # Remove parentheses containing "remaster" or "remastered" (case-insensitive)
    cleaned = re.sub(r'\s*\([^)]*remaster(?:ed)?[^)]*\)', '', track_name, flags=re.IGNORECASE)
    # Remove square brackets containing "remaster" or "remastered" too
    cleaned = re.sub(r'\s*\[[^\]]*remaster(?:ed)?[^\]]*\]', '', cleaned, flags=re.IGNORECASE)
    # Clean up multiple spaces and strip
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    
    return cleaned


def unicode_map(text: str) -> str:
    """Normalise unicode characters to standard forms.
        
    :param text: Text to normalise
    :return: Text with normalised unicode characters
    """
    normalised = unicodedata.normalize("NFKD", text)
    normalised = _replace_quote_variants(normalised)
    normalised = _replace_double_quotes(normalised)
    return normalised

def _replace_quote_variants(text: str) -> str:
    """Replace various single and double quote unicode variants.
    
    :param text: Text with potential quote variants
    :return: Text with normalised quotes
    """
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201B", "'")
    text = text.replace("\u201C", '"').replace("\u201D", '"')
    return text

def _replace_double_quotes(text: str) -> str:
    """Replace double single quotes with double quotes.
    
    :param text: Text with potential double single quotes
    :return: Text with normalised double quotes
    """
    text = text.replace("''", '"')
    return text

def apply_special_map(text: str) -> str:
    """Replace special Nordic/European characters with ASCII equivalents.
    
    :param text: Text with potential special characters
    :return: Text with special characters replaced
    """
    special_map = _get_special_character_map()
    for original_char, replacement in special_map.items():
        text = text.replace(original_char, replacement)
    return text

def _get_special_character_map() -> dict[str, str]:
    """Get mapping of special characters to ASCII equivalents.
    
    :return: Dictionary mapping special characters to replacements
    """
    special_map = {
        '\u00D8': 'O',
        '\u00F8': 'o',
        '\u00D6': 'Oe',
        '\u00F6': 'oe',
        '\u00C5': 'A',
        '\u00E5': 'a'
    }
    return special_map

def apply_single_artist_exceptions(text: str) -> str:
    """Apply regex substitutions for single-artist exception patterns.
    
    :param text: Text to process
    :return: Text with exceptions applied
    """
    if not text:
        return text
    
    result = text
    for pattern, replacement in SINGLE_ARTIST_EXCEPTIONS.items():
        result = pattern.sub(replacement, result)
    return result

def normalise_track_name(name: Optional[str]) -> str:
    """Normalise track or remix fragment to simple ASCII lowercased form.

    :param name: Track name to normalise
    :return: Normalised track name
    """
    if not name:
        return ""

    normalised = unicode_map(name)
    normalised = apply_single_artist_exceptions(normalised)
    normalised = apply_special_map(normalised)
    normalised = _convert_to_ascii_lowercase(normalised)
    normalised = _collapse_whitespace(normalised)
    normalised = _normalise_radio_edit_variants(normalised)
    
    return normalised

def _convert_to_ascii_lowercase(text: str) -> str:
    """Convert text to ASCII and lowercase.
    
    :param text: Text to convert
    :return: ASCII lowercase text
    """
    ascii_text = text.encode("ascii", "ignore").decode()
    lowercase_text = ascii_text.lower()
    return lowercase_text

def _collapse_whitespace(text: str) -> str:
    """Collapse multiple whitespace characters to single space.
    
    :param text: Text with potential multiple spaces
    :return: Text with normalised whitespace
    """
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed

def _normalise_radio_edit_variants(text: str) -> str:
    """Collapse radio edit and radio-edit variants to just edit.
    
    :param text: Text with potential radio edit variants
    :return: Text with normalised radio edits
    """
    normalised = re.sub(r"\bradio[\s-]?edit\b", "edit", text, flags=re.IGNORECASE)
    return normalised


def canonicalise_remixer(name: str) -> str:
    """Produce canonical key for grouping remixer names.

    Removes diacritics, punctuation and lowercases the string.
    
    :param name: Remixer name to canonicalise
    :return: Canonical remixer key
    """
    if not name:
        return ""
    
    canonical = unicode_map(name)
    canonical = apply_special_map(canonical)
    canonical = _convert_to_ascii_lowercase(canonical)
    canonical = _remove_non_word_characters(canonical)
    canonical = _collapse_whitespace(canonical)
    
    return canonical

def _remove_non_word_characters(text: str) -> str:
    """Remove all characters except word characters, spaces, and hyphens.
    
    :param text: Text to clean
    :return: Text with only word characters, spaces, and hyphens
    """
    cleaned = re.sub(r"[^\w\s-]", "", text)
    return cleaned


def normalise_remix_delimiters(name: Optional[str]) -> str:
    """Normalise remix delimiter formats to use parentheses consistently.
    
    :param name: Track name to normalise
    :return: Track name with normalised delimiters
    """
    if not name:
        return ""
    
    normalised = _convert_brackets_to_parens(name)
    normalised = _convert_dash_segments_to_parens(normalised)
    
    return normalised

def _convert_brackets_to_parens(text: str) -> str:
    """Convert square brackets to parentheses.
    
    :param text: Text with potential square brackets
    :return: Text with square brackets replaced by parentheses
    """
    converted = text.replace("[", "(").replace("]", ")")
    return converted

def _convert_dash_segments_to_parens(text: str) -> str:
    """Convert dash-separated trailing segments to parentheses.
    
    :param text: Text with potential dash-separated segments
    :return: Text with dash segments converted to parentheses
    """
    converted = re.sub(r" - (.+)$", r" (\1)", text)
    return converted


def extract_featured_artist(track_name: str) -> str:
    """Extract featured artist name from track name.
    
    Handles various featuring formats (case-insensitive):
    - A (feat. B), A (feat B)
    - A feat. B, A feat B
    - A (featuring B), A featuring B
    
    Correctly extracts featured artist even when followed by remix info:
    - A (feat. B) (C Remix) → 'B'
    - A (C Remix) (feat. B) → 'B'
    
    :param track_name: Track name potentially containing featured artist
    :return: Featured artist name (empty string if none found)
    """
    if not track_name:
        return ""
    
    # Pattern 1: (feat. B) or (feat B) - parenthesized with optional period
    pattern1 = r'\(feat\.?\s+([^)]+)\)'
    match = re.search(pattern1, track_name, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    
    # Pattern 2: (featuring B) - parenthesized full word
    pattern2 = r'\(featuring\s+([^)]+)\)'
    match = re.search(pattern2, track_name, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    
    # Pattern 3: feat. B or feat B - non-parenthesized, stops at opening paren or end
    pattern3 = r'\bfeat\.?\s+([^(]+?)(?:\s*\(|$)'
    match = re.search(pattern3, track_name, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    
    # Pattern 4: featuring B - non-parenthesized full word, stops at opening paren or end
    pattern4 = r'\bfeaturing\s+([^(]+?)(?:\s*\(|$)'
    match = re.search(pattern4, track_name, re.IGNORECASE)
    if match:
        return match.group(1).strip()
    
    return ""


def split_featured_artists(featured_string: str, known_artists: Optional[set[str]] = None) -> list[str]:
    """Split featured artist string into individual artist names.
    
    If known_artists is provided, checks if the entire featured_string matches
    a known artist name before splitting (handles bands like "Years and Years").
    
    Splits on comma, ampersand, or "and":
    - "B & C" → ["B", "C"]
    - "B, C, D" → ["B", "C", "D"]
    - "B and C" → ["B", "C"]
    - "Years and Years" → ["Years and Years"] (if in known_artists)
    
    :param featured_string: Featured artist string (e.g., from extract_featured_artist)
    :param known_artists: Optional set of known artist names to check against
    :return: List of individual artist names (empty list if input is empty)
    """
    if not featured_string:
        return []
    
    # If we have known artists and this is a complete match, don't split
    if known_artists and featured_string in known_artists:
        return [featured_string]
    
    # Split on comma, ampersand, or "and" (with surrounding whitespace)
    artists = re.split(r',\s*|\s+&\s+|\s+and\s+', featured_string, flags=re.IGNORECASE)
    
    # Strip whitespace and filter empty strings
    return [artist.strip() for artist in artists if artist.strip()]
