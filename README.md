# Spotify Data Analysis

Python pipeline for analysing Spotify listening history exports.

It loads your raw Spotify JSON files, preprocesses plays, computes artist/song/time aggregations, and writes processed datasets that can be explored in Jupyter notebooks.

## What this project answers

- What are my most-played songs and artists?
- How does listening vary by date and hour?
- How much of songs do I usually listen to before skipping?
- Which plays look like remix tracks?

## Project structure

```
SpotifyData/
├── data/
│   ├── raw/                              # Spotify export JSON files
│   │   ├── SpotifyAccountData/
│   │   └── SpotifyExtendedStreamingHistory/
│   └── processed/                        # Generated outputs
├── inputs/
│   └── config.csv                        # Runtime toggles
├── plot/                                 # Visualisation notebooks
├── src/
│   ├── run_pipeline.py                   # Main pipeline orchestrator
│   ├── loader.py                         # Raw JSON + config loading
│   ├── preprocessor.py                   # Cleaning + feature extraction
│   ├── aggregations.py                   # Song/artist aggregations
│   ├── time_aggregation.py               # Time-based listening patterns
│   ├── listeningpattern_song.py          # Song completion distributions
│   ├── remix.py                          # Remix extraction/analysis logic
│   ├── catalog.py                        # Artist catalog models/builder
│   ├── outputs.py                        # Output writers
│   ├── plotting.py                       # Plotter exports
│   ├── plotting_base.py                  # Shared plotting base
│   ├── plotting_topn.py                  # Top-N plotters
│   ├── plotting_calendar.py              # Calendar plotter
│   ├── constants.py                      # Thresholds/keyword constants
│   ├── column_map.py                     # Raw-to-standard column mapping
│   └── text_utils.py                     # Text normalization helpers
├── tests/
└── requirements.txt
```

## Setup

### Prerequisites

- Python 3.10+
- Spotify data export (extended streaming history strongly recommended)

### Installation

```bash
git clone <repository-url>
cd SpotifyData

python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Data location

Put extracted Spotify files in:

- `data/raw/SpotifyAccountData/`
- `data/raw/SpotifyExtendedStreamingHistory/`

The loader reads `Streaming_History_Audio_*.json` from the extended history folder.

## Running the pipeline

```bash
python src/run_pipeline.py
```

This executes:
1. load + preprocess
2. aggregations + patterns
3. optional remix outputs (if enabled)
4. save outputs to `data/processed/`

## Configuration (`inputs/config.csv`)

Supported toggles:

- `adjust_timezone`
- `include_featured_artists`
- `include_remix_artists`
- `calculate_remix_data`

Accepted values are parsed robustly (`1/0`, `true/false`, `yes/no`, etc.).

Current default behavior in your sample config has `calculate_remix_data=0`, so remix summary outputs are skipped.

## Outputs

Core outputs in `data/processed/`:

- `play_summary.csv`
- `plays_per_song.csv`
- `plays_per_song_day.csv`
- `plays_per_song_month.csv`
- `plays_per_song_year.csv`
- `plays_per_artist.csv`
- `plays_per_artist_day.csv`
- `plays_per_artist_month.csv`
- `plays_per_artist_year.csv`
- `listeningpattern_hourly.csv`
- `listeningpattern_daily.csv`
- `song_listening_per_song.csv`
- `song_listening_overall.csv`
- `song_listening_length.csv`
- `artist_catalog.json`

Optional (when `calculate_remix_data=1`):

- `remix_plays.csv`
- `remix_filtered_out.csv`

## Visualisation notebooks

Available notebooks in `plot/`:

- `artist_profile.ipynb`
- `daily_listening_calendar.ipynb`
- `listeningpattern_daily.ipynb`
- `listeningpattern_weekly.ipynb`
- `topN_artists_yearly.ipynb`
- `topN_barchart.ipynb`
- `topN_heatmap.ipynb`

## Development

Run tests:

```bash
python -m pytest -q
```

Style/tooling is managed with `black` + pre-commit hooks.

See [CODING_PRINCIPLES.md](CODING_PRINCIPLES.md) for design conventions.
