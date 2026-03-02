# Minimum play time (milliseconds) to count a track as a "play"
MIN_PLAY_MS = 30 * 1000  # 30 seconds
MAX_PLAY_MS = 60 * 60 * 1000  # 1 hour

# Minimum total plays for a song to be included in filtered aggregations
MIN_PLAYS = 1

# Default decimal places for numerical outputs
OUTPUT_DECIMAL_PLACES = 2

# Minimum listens for song listening pattern analysis
MIN_LISTENS_FOR_PATTERN = 20

# Minimum occurrences of a specific duration to determine song length
MIN_DURATION_OCCURRENCES = 5

# Minimum valid plays to use percentile instead of max for song length
MIN_PLAYS_FOR_PERCENTILE = 10

# Maximum number of remix matches to include in output
REMIX_COLUMNS = 5

# Long trailing phrases
TRAILING_PHRASES = [
    # "",
    "full vocal",
    "extended",
    "club",
    "cruise",
    "LP",
    '12"',
    '12" dance',
    '12" disco',
    '12" original',
    '12" choice',
    '12" autobahn',
    "original",
    "Original Extended 12-Inch",
    'club 12"',
    'original 12"',
    'special 12"',
    "classic vocal",
    "naked",
    "garage",
    "sunday morning",
    "original re",
    "vocal",
    "classic club",
    "short",
    "festival",
    "single",
    '7"',
    '10"',
    "dance",
    "vox",
    "underground",
    "album",
    "main",
    "future rave",
    "100\\%",
    "disco",
    "3am",
    "jungle",
    "house",
    "original bump",
    "midnight snack",
    "rain",
    "cinematic way",
    "audiotree live",
    "'s acid journey",
    "'s midnight",
    "rattlesnake",
    "'s heavenly house",
    "'s disco",
    "'s king",
    "'s Herd",
    "live",
    "New Stereo",
    "Stereo",
    "classic",
    "uk",
    "spanish",
    "english",
    "shorter",
    "exotic disco",
    "'s",
    "'s underground",
    "'s Drum 'n' Bass",
    "Steppers",
    "Coca-Cola Celebration",
    "Pride",
    "'s International",
    "Director's Cut Classic",
    "'s Let's Get Ravey",
    "'s Paradise",
    "'s Circle Motive",
    "'s Discotronic",
    "'s High",
    "Jon's B-side breakdown",
    "'s Peak Freak",
    "2 Step",
    "UK Funky",
    "sunrise",
    "UKG 2 Step",
    "'La Revolucion' Vocal",
    "Original Boom",
    "Cosmos",
    "AFTR:HRS",
    "Original Phreak",
    "Orignal",
    "Alternative",
    "numb",
    "instrumental",
    "beat",
    "the",
    "6:23 dark",
    "6:23 dark extended",
    "retail",
    "tribal",
    "dark",
    "'s dark",
    "'s star trunk funk",
    "'s star trunk funkin'",
    "disco bias",
    "new generation",
    "sunset",
    "7 inch",
    "Day",
    "'s Special Request",
    "Ext",
    "ghetto",
    "return to the sun",
    "'s classic deluxe",
    "big love",
    "short dirty",
    "orginal anthem",
    "just 17",
    "s Wild, but not Crazy",
    "for descpacio",
    "sped up tiktok",
    "'s Tuff Jam",
    "franceman",
    "chill",
    "'s AFTR:HRS",
    "red face",
    "Trident Recording Session & Reduction",
    "U.K.",
    "U.S.",
    "Vocal Video",
    "Bump 'N' Go",
    '7 "',
    '7" Radio',
    "'s Funky Shizzle",
    "under pressure",
    "big room",
    "dirty",
    "original dirty",
    "prinz",
    "dark garage",
    "funhouse",
    "roller's revival",
    "mixtape version",
    "mixtape",
    "edition",
]

# Remix keywords
REMIX_KEYWORDS = [
    "remix",
    "edit",
    "rework",
    "vip",
    "bootleg",
    "dub",
    "flip",
    "refix",
    "mix",
    "re-",
    "mixtape",
    "edition",
]

# Word boundary separators for artist name matching
WORD_SEPARATORS = " -–—&/"


# Known single-artist phrases that contain separators and should NOT be split.
SINGLE_ARTIST_EXCEPTIONS = {
    # compiled regex -> display replacement
    # Example: "Bump & Flex" should not be split into "Bump" and "Flex"
    __import__("re").compile(
        r"\bbump\s*[&]\s*flex\b", flags=__import__("re").IGNORECASE
    ): "Bump 'N' Flex",
    __import__("re").compile(
        r"\bcoke\s*[&]\s*rum\b", flags=__import__("re").IGNORECASE
    ): "Coke & Rum",
    __import__("re").compile(
        r"\bdub[-\s]*a[-\s]*holics\b", flags=__import__("re").IGNORECASE
    ): "Dubaholics",
}

# Build combined trailing phrases (pairs of trailing phrase + keyword)
COMBINED_TRAILING = []
for phrase in TRAILING_PHRASES:
    for kw in REMIX_KEYWORDS:
        COMBINED_TRAILING.append(f"{phrase} {kw}")
        COMBINED_TRAILING.append(f"{kw} {phrase}")

# Use a set to deduplicate and then sort longest → shortest
TRAILING_REMIX_PHRASES = sorted(
    set(TRAILING_PHRASES) | set(REMIX_KEYWORDS) | set(COMBINED_TRAILING),
    key=len,
    reverse=True,
)
