"""Tests for featured artist extraction and splitting functionality."""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).resolve().parent.parent))

from src.pipeline.text_utils import extract_featured_artist, split_featured_artists


def test_extract_featured_artist():
    """Test extraction of featured artist strings from track names."""
    test_cases = [
        # Parenthesized with period: (feat. X)
        ("Andromeda (feat. DRAM) (Purple Disco Machine Remix)", "DRAM"),
        # Parenthesized without period: (Feat X)
        ("Good Luck (Feat Lisa Kekaula)", "Lisa Kekaula"),
        # Parenthesized full word: (Featuring X)
        (
            "Morning After Dark (Featuring Nelly Furtado & SoShy)",
            "Nelly Furtado & SoShy",
        ),
        # Non-parenthesized with following parens: featuring X (Y)
        ("Desire featuring Fiora (Extended Mix)", "Fiora"),
        # Non-parenthesized at end: featuring X
        ("Guess featuring Billie Eilish", "Billie Eilish"),
        # "featured" (not "featuring") - should return empty
        (
            "Where Love Lives (Classic Club Mix - featured on the John Lewis Christmas Advert 2025)",
            "",
        ),
        # No featured artist
        ("Migration Feathers", ""),
    ]

    print("\nTesting extract_featured_artist():\n")
    for track, expected in test_cases:
        result = extract_featured_artist(track)
        status = "✓" if result == expected else "✗"
        print(f"{status} Track: {track}")
        print(f'  Expected: "{expected}"')
        print(f'  Got: "{result}"')
        print()


def test_split_featured_artists():
    """Test splitting of featured artist strings with known artist protection."""
    known_artists = {
        "Years and Years",
        "DRAM",
        "Nelly Furtado",
        "SoShy",
    }

    test_cases = [
        "Morning After Dark (Featuring Nelly Furtado & SoShy)",
        "No Good 4 Me (feat. Megaman, Romeo and Lisa Maffia)",
        "Don't Wanna Know (feat. Di & Skibadee)",
        "Prayer (feat. Nicolette Krebitz, Udo Kier) (Gui Boratto Mix)",
        "Fetti (feat. Da$H, Maxo Kream)",
        "Andromeda (feat. DRAM) (Purple Disco Machine Remix)",  # Single artist
        "Migration Feathers",  # No featured artist
        "Money (feat. Kah-Lo, Mr Eazi & Davido)",
        "Get Lucky (Radio Edit) (feat. Pharrell Williams and Nile Rodgers)",
        "Sunlight (feat. Years and Years) (Darius Remix)",
        "My Love (feat. Major Lazer, WizKid, Dua Lipa)",
        "Gravel Pit (feat. RZA, Method Man, Ghostface Killah, Raekwon & U-God)",
        "I'll Be Missing You (feat. Faith Evans, 112)",
    ]

    print("\nTesting split_featured_artists() with known_artists:\n")
    for track in test_cases:
        featured = extract_featured_artist(track)
        artists_without = split_featured_artists(featured)
        artists_with = split_featured_artists(featured, known_artists)

        print(f"Track: {track}")
        print(f'Featured String: "{featured}"')
        print(f"Split (no known): {artists_without}")
        if artists_without != artists_with:
            print(f"Split (with known): {artists_with} ← PROTECTED")
        print()


if __name__ == "__main__":
    test_extract_featured_artist()
    test_split_featured_artists()
