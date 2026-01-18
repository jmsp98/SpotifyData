import re
import unicodedata
from typing import Optional
from src.constants import SINGLE_ARTIST_EXCEPTIONS

def unicode_map(text: str) -> str:
    """Normalize unicode characters to standard forms.
        
    :param text: Text to normalize
    :return: Text with normalized unicode characters
    """
    normalized = unicodedata.normalize("NFKD", text)
    normalized = _replace_quote_variants(normalized)
    normalized = _replace_double_quotes(normalized)
    return normalized

def _replace_quote_variants(text: str) -> str:
    """Replace various single and double quote unicode variants.
    
    :param text: Text with potential quote variants
    :return: Text with normalized quotes
    """
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201B", "'")
    text = text.replace("\u201C", '"').replace("\u201D", '"')
    return text

def _replace_double_quotes(text: str) -> str:
    """Replace double single quotes with double quotes.
    
    :param text: Text with potential double single quotes
    :return: Text with normalized double quotes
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

def normalize_track_name(name: Optional[str]) -> str:
    """Normalize track or remix fragment to simple ASCII lowercased form.

    :param name: Track name to normalize
    :return: Normalized track name
    """
    if not name:
        return ""

    normalized = unicode_map(name)
    normalized = apply_single_artist_exceptions(normalized)
    normalized = apply_special_map(normalized)
    normalized = _convert_to_ascii_lowercase(normalized)
    normalized = _collapse_whitespace(normalized)
    normalized = _normalize_radio_edit_variants(normalized)
    
    return normalized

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
    :return: Text with normalized whitespace
    """
    collapsed = re.sub(r"\s+", " ", text).strip()
    return collapsed

def _normalize_radio_edit_variants(text: str) -> str:
    """Collapse radio edit and radio-edit variants to just edit.
    
    :param text: Text with potential radio edit variants
    :return: Text with normalized radio edits
    """
    normalized = re.sub(r"\bradio[\s-]?edit\b", "edit", text, flags=re.IGNORECASE)
    return normalized


def canonicalize_remixer(name: str) -> str:
    """Produce canonical key for grouping remixer names.

    Removes diacritics, punctuation and lowercases the string.
    
    :param name: Remixer name to canonicalize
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


def normalize_remix_delimiters(name: Optional[str]) -> str:
    """Normalize remix delimiter formats to use parentheses consistently.
    
    :param name: Track name to normalize
    :return: Track name with normalized delimiters
    """
    if not name:
        return ""
    
    normalized = _convert_brackets_to_parens(name)
    normalized = _convert_dash_segments_to_parens(normalized)
    
    return normalized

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
