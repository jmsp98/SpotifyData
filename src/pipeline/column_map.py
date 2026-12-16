# ========================================
# Column map for Spotify JSON fields
# Maps raw JSON keys to standardised column names
# ========================================

COLUMN_MAP = {
    "ts": "timestamp",
    "platform": "platform",
    "ms_played": "msPlayed",
    "conn_country": "country",
    "master_metadata_track_name": "trackName",
    "master_metadata_album_artist_name": "artistName",
    "master_metadata_album_album_name": "albumName",
    "spotify_track_uri": "spotifyTrackURI",
    "episode_name": "episodeName",
    "episode_show_name": "episodeShowName",
    "spotify_episode_uri": "spotifyEpisodeURI",
    "audiobook_title": "audiobookTitle",
    "audiobook_uri": "audiobookURI",
    "audiobook_chapter_uri": "audiobookChapterURI",
    "audiobook_chapter_title": "audiobookChapterTitle",
    "reason_start": "reasonStart",
    "reason_end": "reasonEnd",
    "shuffle": "shuffle",
    "skipped": "skipped",
    "offline": "offline",
    "offline_timestamp": "offlineTimestamp",
    "incognito_mode": "incognitoMode",
}

# Raw fields that are never kept: IP addresses are private and unused by the
# dashboard, so they are dropped before processing and never cached.
EXCLUDED_RAW_COLUMNS = ("ip_addr", "ipAddress")
