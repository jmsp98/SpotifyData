import pytest
from src.text_utils import extract_remix_artist


class TestExtractRemixArtist:
    """Test remix artist extraction from track names."""
    
    @pytest.fixture
    def artists(self):
        """Known artists for matching."""
        return [
            "Purple Disco Machine",
            "Sunship",
            "Crazy P",
            "Greg Wilson",
        ]
    
    @pytest.fixture
    def sorted_artists_with_lower(self, artists):
        """Pre-sorted artists with lowercase versions."""
        return [(a, a.lower()) for a in sorted(artists, key=len, reverse=True)]
    
    def test_purple_disco_machine_remix(self, sorted_artists_with_lower):
        """Test extraction from nested parentheses with featured artist."""
        track = "Andromeda (feat. DRAM) (Purple Disco Machine Remix)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result == "Purple Disco Machine"
    
    def test_sunship_radio_edit(self, sorted_artists_with_lower):
        """Test extraction with Radio Edit keyword."""
        track = "Flowers (Sunship Radio Edit)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result == "Sunship"
    
    def test_crazy_p_remix(self, sorted_artists_with_lower):
        """Test simple remix in parentheses."""
        track = "Clair De Lune (Crazy P Remix)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result == "Crazy P"
    
    def test_greg_wilson_longest_match(self, sorted_artists_with_lower):
        """Test that longest artist match is preferred."""
        track = "Does It Make You Feel Good? (Greg Wilson & Ché Wilson Remix)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result == "Greg Wilson"
    
    def test_unknown_artist_returns_none(self, sorted_artists_with_lower):
        """Test that unknown remix artist returns None."""
        track = "Let It Happen (Soulwax Remix)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result is None
    
    def test_no_parentheses_returns_none(self, sorted_artists_with_lower):
        """Test track without parentheses returns None."""
        track = "Regular Song Title"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result is None
    
    def test_no_remix_keyword_returns_none(self, sorted_artists_with_lower):
        """Test parentheses without remix keyword returns None."""
        track = "Song Title (Live Version)"
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result is None
    
    def test_empty_track_name_returns_none(self, sorted_artists_with_lower):
        """Test empty track name returns None."""
        result = extract_remix_artist("", sorted_artists_with_lower)
        assert result is None
    
    def test_brackets_converted_to_parentheses(self, sorted_artists_with_lower):
        """Test that brackets should already be converted to parentheses before this function is called."""
        # In actual pipeline, normalise_remix_delimiters converts brackets to parentheses
        # So this function only needs to handle parentheses
        track = "Song Title (Crazy P Remix)"  # Already converted from [Crazy P Remix]
        result = extract_remix_artist(track, sorted_artists_with_lower)
        assert result == "Crazy P"
