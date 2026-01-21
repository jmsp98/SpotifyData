# Spotify Data Analysis

A Python-based data pipeline for analysing Spotify streaming history. This project processes raw Spotify export data to generate insights about listening patterns, top songs and artists, remix detection, and song completion rates.

## Overview

This repository analyses your personal Spotify data to answer questions like:
- What are my most-played songs and artists over time?
- How do my listening patterns vary by hour of day or day of week?
- How much of each song do I actually listen to before skipping?
- Which remixes appear in my listening history?
- How has my listening behaviour changed year-over-year?

## Project Structure

```
SpotifyData/
├── data/
│   ├── raw/                           # Raw Spotify export data (JSON files)
│   │   ├── SpotifyAccountData/        # Standard account data export
│   │   └── SpotifyExtendedStreamingHistory/  # Extended streaming history
│   └── processed/                     # Generated CSV outputs
├── src/                               # Source code
│   ├── run_pipeline.py               # Main pipeline runner
│   ├── loader.py                     # Data loading from JSON
│   ├── aggregations.py               # Play count aggregations
│   ├── time_aggregation.py           # Hourly/daily listening patterns
│   ├── listeningpattern_song.py      # Song completion analysis
│   ├── remix.py                      # Remix detection
│   ├── outputs.py                    # CSV output handling
│   ├── constants.py                  # Configuration constants
│   ├── column_map.py                 # Column name mappings
│   └── text_utils.py                 # Text processing utilities
├── plot/                             # Jupyter notebooks for visualisation
├── tests/                            # Unit tests
├── inputs/                           # Configuration files
└── requirements.txt                  # Python dependencies
```

## Getting Started

### Prerequisites

- Python 3.10 or higher
- Spotify data export (both standard and extended streaming history recommended)

### Installation

1. Clone the repository:
   ```bash
   git clone <repository-url>
   cd SpotifyData
   ```

2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On macOS/Linux
   # or
   venv\Scripts\activate     # On Windows
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

### Obtaining Your Spotify Data

1. Request your data from Spotify:
   - Go to [Spotify Privacy Settings](https://www.spotify.com/account/privacy/)
   - Request both "Account data" and "Extended streaming history"
   - Wait for Spotify to email you the download links (can take up to 30 days)

2. Extract the downloaded files into the appropriate directories:
   - Account data → `data/raw/SpotifyAccountData/`
   - Extended streaming history → `data/raw/SpotifyExtendedStreamingHistory/`

### Running the Pipeline

Run the full analysis pipeline:

```bash
python src/run_pipeline.py
```

This will:
1. Load and clean the raw JSON data
2. Compute all aggregations and statistics
3. Save results to `data/processed/`

## Output Files

The pipeline generates the following CSV files in `data/processed/`:

### Play Statistics
- `play_summary.csv` - Overall listening statistics
- `plays_per_song.csv` - Total plays per song (filtered by minimum threshold)
- `plays_per_song_day.csv` - Daily plays per song
- `plays_per_song_month.csv` - Monthly plays per song
- `plays_per_song_year.csv` - Yearly plays per song
- `plays_per_artist.csv` - Total plays per artist
- `plays_per_artist_day.csv` - Daily plays per artist
- `plays_per_artist_month.csv` - Monthly plays per artist
- `plays_per_artist_year.csv` - Yearly plays per artist

### Listening Patterns
- `listeningpattern_hourly.csv` - Listening distribution by hour of day
- `listeningpattern_daily.csv` - Listening distribution by day of week
- `song_listening_per_song.csv` - Completion percentage per individual song
- `song_listening_overall.csv` - Overall listening completion patterns
- `song_listening_length.csv` - Play distribution by song duration

### Remix Analysis
- `remix_plays.csv` - Detected remixes with play counts
- `remix_filtered_out.csv` - Remixes that were filtered from main analysis

## Visualisations

The `plot/` directory contains Jupyter notebooks for creating visualisations:
- `listeningpattern_daily.ipynb` - Daily listening pattern charts
- `listeningpattern_weekly.ipynb` - Weekly listening trends
- `topN_artists_yearly.ipynb` - Top artists evolution over time
- `topN_songs_eachyear.ipynb` - Top songs for each year
- `topN_barchart.ipynb` - Bar chart visualisations
- `topN_flashhits.ipynb` - Songs with sudden popularity spikes
- `topN_heatmap.ipynb` - Heatmap visualisations

## Configuration

Key settings can be adjusted in `src/constants.py`:
- `MIN_PLAYS` - Minimum play count threshold for including songs in analysis
- `MIN_LISTENS_FOR_PATTERN` - Minimum listens required for song completion analysis
- `MIN_PLAY_MS` - Minimum play duration in milliseconds to count as a valid listen

## Development

### Running Tests

```bash
pytest tests/
```

### Code Style

This project follows the principles outlined in [CODING_PRINCIPLES.md](CODING_PRINCIPLES.md), including:
- Object-oriented design with single-responsibility classes
- Comprehensive type hints and docstrings
- Small, focused methods with clear naming
- High test coverage for core functionality

## Key Features

### Song Listening Analysis
Determines what percentage of each song you typically listen to before skipping. Uses sophisticated logic to determine true song length (mode, 90th percentile, or max) and calculates completion rates.

### Remix Detection
Identifies remix versions of songs in your listening history using fuzzy text matching and pattern detection.

### Time-Based Aggregations
Analyses how your listening habits vary by:
- Hour of day
- Day of week
- Month
- Year

### Configurable Thresholds
Filters out low-play-count songs and applies minimum thresholds to ensure statistical significance in pattern analysis.

## Licence

[Specify your licence here]

## Contributing

[Add contribution guidelines if this is a public project]

## Acknowledgements

Data sourced from Spotify's privacy data export feature.
