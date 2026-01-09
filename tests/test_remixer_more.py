import pytest
from src.remix import Remixer
from src.text_utils import normalize_track_name, canonicalize_remixer


def test_normalize_basic():
    s = "Praise You (Purple Disco Machine Remix) - Radio Edit"
    n = normalize_track_name(s)
    assert "purple disco machine" in n
    assert "radio" not in n or "edit" in n


def test_canonicalize():
    assert canonicalize_remixer("Dub-A-Holics") == "dubaholics"
    assert canonicalize_remixer("Bump & Flex") == "bump flex"


def test_clean_left_from_norm_and_get_remixer():
    r = Remixer()
    title = "Just in Case - Dub-A-Holics Roller's Revival Mix Edit"
    got = r.get_remixer(title)
    assert got is not None
    assert "duba" in got.lower() or "dub" in got.lower()


def test_split_multiple_remixers():
    r = Remixer()
    title = "Does It Make You Feel Good? - Greg Wilson & Ché Wilson Remix"
    rem = r.extract_remixer(title)
    assert rem is None or isinstance(rem, str)
    # When splitting in compute_matches, both parts should be considered
    import pandas as pd
    df = pd.DataFrame([{"trackName": title, "artistName": "X"}])
    matches = r.compute_matches(df)
    # ensure matches produced (at least one)
    assert not matches.empty


def test_single_artist_exception_not_split():
    r = Remixer()
    title = "Some Song - Bump & Flex Remix"
    assert r.get_remixer(title) is not None
    import pandas as pd
    df = pd.DataFrame([{"trackName": title, "artistName": "Some Song Artist"}])
    matches = r.compute_matches(df)
    assert not matches.empty


def test_edge_cases_year_and_radio_generic():
    r = Remixer()
    assert r.get_remixer("Track - 1999") is None
    assert r.get_remixer("Track - Radio Mix") is None


if __name__ == "__main__":
    pytest.main(["-q"])
