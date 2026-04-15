import pandas as pd

from src.pipeline.remix import Remixer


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
        {
            "trackName": "Does It Make You Feel Good? - Greg Wilson & Ché Wilson Remix",
            "artistName": "Artist X",
        },
        {
            "trackName": "Some Song - Bump & Flex Remix",
            "artistName": "Some Song Artist",
        },
        {"trackName": "Song - DJ Naughty (UK Funky Remix)", "artistName": "DJ Naughty"},
    ]
    df = pd.DataFrame(rows)
    matches = r.compute_matches(df)
    assert not matches.empty
    plays = r.compute_plays()
    assert "remixer" in plays.columns
    assert plays.shape[0] >= 1


def test_fallback_parentheses_and_dash_cases():
    r = Remixer()
    examples = [
        ("Stardust - Music Sounds Better With You (Charlmes Remix)", "Charlmes"),
        (
            "Praise You (Purple Disco Machine Remix) - Radio Edit",
            "Purple Disco Machine",
        ),
    ]
    for title, expected in examples:
        got = r.get_remixer(title)
        assert got == expected


def test_damian_lazarus_reshape():
    r = Remixer()
    title = "Sound Of Freedom - Damian Lazarus Re-Shape"
    assert r.get_remixer(title) == "Damian Lazarus"


def test_radio_trailing_variants():
    r = Remixer()
    examples = [
        ("You Got The Love - Now Voyager Radio Mix", "Now Voyager"),
        ("I Went Too Far - MK Remix / Radio Version", "MK"),
        ("Home (feat. Nico Santos) - Marcapasos Radio Remix", "Marcapasos"),
    ]
    for title, expected in examples:
        assert r.get_remixer(title) == expected


# def test_various_real_world_cases():
#     r = Remixer()
#     examples = [
#         ("Feel Your Rhythm (Daithi Remix) [feat. Rusangano Family & Senita]", "Daithi"),
#         ("It'll All Be Over - DJ Koze Remix - Radio Edit", "DJ Koze"),
#         ("So in Love With You (Full Intention 7\" Remix) [Radio Edit] [Remastered]", "Full Intention"),
#         ("Break My Heart (Moodymann Remix) [Mixed]", "Moodymann"),
#         ("Don't Call Me Baby - Mousse T. Remix - Edit", "Mousse T."),
#         ("HyperParadise - Flume Mixtape Version", "Flume"),
#         ("Don't Go - Gerd Janson Re-Work - Shorter Edit", "Gerd Janson"),
#         ("Typically Her (Kaytranada Edition)", "Kaytranada"),
#         ("Test & Recognise - Flume Re-work", "Flume"),
#         ("Don't Call - Guy Gerber Rework - Radio Edit", "Guy Gerber"),
#     ]
#     for title, expected in examples:
#         got = r.get_remixer(title)
#         assert got == expected, f"{title} -> expected {expected}, got {got}"
