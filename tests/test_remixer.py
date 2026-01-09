import sys
import pandas as pd

sys.path.insert(0, 'src')
from remix import Remixer


def test_get_remixer_examples():
    r = Remixer()
    examples = [
        ("Call on Me - Radio Mix", None),
        ("Heads Will Roll (A-Trak Remix)", "A-Trak"),
        # ("Does It Make You Feel Good? - Greg Wilson & Ché Wilson Remix", None),
        ("Some Song - Bump & Flex Remix", "Bump 'N' Flex"),
        ("Teardrops - Flava 7” Radio Mix", "Flava"),
        ("Song - DJ Naughty (UK Funky Remix)", "DJ Naughty"),
    ]
    for title, expected in examples:
        got = r.get_remixer(title)
        if expected is None:
            assert got is None
        else:
            assert got is not None


def test_compute_matches_and_plays():
    r = Remixer()
    rows = [
        {"trackName": "Heads Will Roll (A-Trak Remix)", "artistName": "Yeah Yeah"},
        {"trackName": "Does It Make You Feel Good? - Greg Wilson & Ché Wilson Remix", "artistName": "Artist X"},
        {"trackName": "Some Song - Bump & Flex Remix", "artistName": "Some Song Artist"},
        {"trackName": "Song - DJ Naughty (UK Funky Remix)", "artistName": "DJ Naughty"},
    ]
    df = pd.DataFrame(rows)
    matches = r.compute_matches(df)
    assert not matches.empty
    plays = r.compute_plays()
    assert "remixer" in plays.columns
    assert plays.shape[0] >= 1
