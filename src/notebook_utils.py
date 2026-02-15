"""Utility functions for use in Jupyter notebooks."""

import difflib
from typing import List

def find_close_matches(word: str, possibilities: List[str], n: int = 5, cutoff: float = 0.6) -> List[str]:
    """Find close matches for a string in a list of possibilities.
    
    Wrapper around difflib.get_close_matches.
    
    :param word: The string to find matches for
    :param possibilities: List of possible strings to match against
    :param n: Maximum number of matches to return
    :param cutoff: Similarity threshold (0-1), higher is stricter
    :return: List of close matches
    """
    return difflib.get_close_matches(word, possibilities, n=n, cutoff=cutoff)
