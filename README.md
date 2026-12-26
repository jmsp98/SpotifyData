# Listening History Dashboard

Explore your own listening history in your browser: top artists, songs
and albums, yearly "Your Music in Full" summaries, listening clocks, and a lookup for any
artist. The dashboard runs on your Mac. If you opt in to artwork, it sends
artist names to TheAudioDB as described below.

## What you need

- A Mac with an internet connection (for setup only)
- Your Spotify **Extended Streaming History** export (steps below)

## Step 1: Get your data from Spotify

1. Go to <https://www.spotify.com/account/privacy/> and sign in.
2. Under **Download your data**, tick **Extended streaming history** and request it.
3. Spotify emails you a link, usually within a few days. Download and unzip it.

## Step 2: Download this project

Clone it with git, or on GitHub click **Code → Download ZIP** and unzip it.

## Step 3: Run setup (once)

Double-click **`setup.command`**.

- The first time, macOS may say it can't verify the file. Right-click it, choose
  **Open**, then **Open** again.
- Setup installs everything it needs and creates the data folder. This takes a
  minute or two.

## Step 4: Add your data

Copy the `Streaming_History_Audio_*.json` files from your Spotify export into:

```
data/raw/SpotifyExtendedStreamingHistory/
```

## Step 5: Open the dashboard

Double-click **`launch.command`**. Your browser opens the dashboard. The first
start processes your data and takes a little while; later starts are fast. Close
the Terminal window to stop the dashboard.

When you import two or more files, the dashboard checks for identical files and
overlapping date ranges. A notice on Home flags identical files. Open **Imported
history** on Home to review the findings without displaying filenames or individual
records, including counts it could not compare, such as those with missing or
unparseable timestamps. Podcast and audiobook records without a song are excluded
from comparison counts, but records of all kinds with parseable string timestamps
still contribute to file date ranges. These checks and counts are not performed
for a single file. The summary describes the processed import and may use saved
results; it is not a live check. Relaunch after changing files.

File numbers refer to the imported files named like
`Streaming_History_Audio_*.json`, ordered by their names at import, starting with
File 1. This computer ordering can differ from Finder's order, including for
numbers and capital letters. Files may have changed since then, so do not identify
or remove a file by number alone. Check your exports and their contents locally.

All imported rows are retained, subject to the usual listening-statistics filters;
overlapping exports can count the same listening more than once. Records with the
same time, artist, song and duration are not necessarily duplicates: genuine
repeats can match too, and zero matches do not rule out overlap. Each count compares
only the two files named beside it, not distinct listening events; do not add
counts together. Records without a usable time, artist, song or duration cannot be
compared. Before changing files, stop the dashboard and make a private backup.
Move unneeded files out of the history folder, then relaunch. Check what you need
first: a newer export may not contain all your older history. Never upload history
or cache files for help.

## Rediscover music

Open **Rediscover** to find songs you played often but have not heard recently
in your imported history. The defaults are 25 plays and two calendar years;
both can be changed. The reference date is your latest included record, not
today, so a dated export does not imply you stopped listening afterwards. Short
records count towards the last-heard date, but not the play total. Select a song
to see its history or view its all-time song profile in Lookup. When its exported
track identifier is unambiguous, you can also open it on Spotify. Opening that
link leaves the local dashboard.

## Optional Genre Refresh

`launch.command` picks up new listening history and opens with your last saved genres. When there's new music to classify, improved matching rules, or a new Discogs dump, choose whether to refresh first or open now. Press Enter to open now, or double-click **`refresh-genres.command`** later.

For release-based genres, put the matching compressed **releases** and **artists** dumps in `data/discogs/`. A catalogue rebuild takes longer and asks before starting. A **masters** dump can also supply album genres and styles on its own. A failed or skipped refresh keeps your saved genres. The dashboard displays the results; it does not offer controls that change genre processing.

## Optional Artist Artwork

Open **Optional artist artwork** in the dashboard to review the privacy notice
and explicitly allow artwork. With permission, the Artists tab can display
images for the all-time top 10 artists when that section is open. Artist names
and your IP address are shared with [TheAudioDB](https://www.theaudiodb.com/).
Permission is remembered; images and lookup results are stored locally for a
limited time. Select **Turn off and delete artwork** to revoke permission and
delete the artwork cache. While artwork is off, no new requests are scheduled.
A request already authorised may still start or finish; an in-flight request
cannot be recalled. Images already sent to your browser may remain visible until
a later update. If a warning says revocation failed, fix the storage problem and
retry; it may not have been saved. If artwork is unavailable because another
artwork process holds the cache, close it, restart and retry revocation.

To prepare artist images in advance, close the dashboard and double-click
**`predownload-artwork.command`**. It explains what it sends and asks for your
permission before reading history or contacting TheAudioDB. It checks the
all-time top 10 artists, reuses cached results and reports progress. It also lets
you turn permission off and delete the cache. Artwork in yearly and other views,
albums and custom ranges is not yet supported. Missing images use placeholders;
the rest of the dashboard works offline.

## How listening is counted

The dashboard includes music only. Podcasts and audiobooks in audio exports are
excluded, and video history files are not read.

Music records from 30 seconds up to and including one hour count as plays;
shorter records count as skips. Listening time includes both, regardless of the
export's skip flag. Records longer than one hour are excluded from all listening
statistics, charts and rankings, without changing their reported durations. The
home page shows how many were excluded and lets you review their song, artist,
album, end time and reported duration.
Missing, negative, malformed and non-finite durations are excluded from both
counts and listening time, and the Overview reports how many were excluded.
A duration cannot exceed the time between the Unix epoch (1 January 1970 UTC)
and the record's timestamp: that would put its start before the epoch. Records
with an invalid, missing or pre-epoch timestamp, or an impossible duration, are
also excluded from counts and time. These unknown durations are not included in
the longer-than-one-hour review. Incorrect but plausible durations of one hour
or less can still inflate totals.

In artist detail charts, songs with at most the greater of five plays or 2% of
the artist's plays (rounded down to a whole play) are grouped as Other. Overview
uses all-time plays; Your Music in Full uses plays in the selected year. Album
detail charts show every song. The Lookup artist-by-year chart instead shows the
top eight songs and groups the rest as Other, to keep its labelled legend manageable. Discovery
details show every song in the selected year and group single-play songs in the
all-time chart to retain detail in the smaller discovery-year breakdown.

Lookup compares individual artists or songs with each other. It does not offer
an average: the previous artist baseline counted all music plays per active
month, and the song baseline applied an arbitrary multiplier to that number.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Setup has not been run yet" | Double-click `setup.command` first. |
| "No Spotify data found" | Put the `Streaming_History_Audio_*.json` files in the folder from Step 4. |
| macOS blocks the `.command` file | Right-click → **Open** → **Open**. |
| Browser didn't open | Visit <http://127.0.0.1:8050> (the Terminal window shows the exact address). |

---

## For developers

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                  # install runtime + dev dependencies
uv run python scripts/run_dashboard.py   # start the dashboard
uv run python scripts/run_dashboard.py --reprocess   # ignore the cache
uv run pre-commit install                # enable black + hygiene hooks
uv run pytest                            # run offline synthetic-data tests
```

The launcher is local-only. For deliberate remote access through the Python API,
bind `DashboardApp.run(host="<numeric IP>", port=8050)` to the specific interface
and use that IP and port in the browser. Remote access is unauthenticated: any
remote client can forge a Host header. Host validation protects against DNS
rebinding, not LAN authentication. Do not expose the dashboard to an untrusted
network. Wildcard binds are rejected; hostnames (other than `localhost`) and
HTTPS proxies are not supported.
See [dashboard access details](docs/artwork-service.md) for the authority policy.

```
src/
├── pipeline/    # loader → preprocessor → aggregations → runner
└── dashboard/   # Dash app, cache, theme and one module per tab
scripts/run_dashboard.py   # entry point
```

See [CODING_PRINCIPLES.md](CODING_PRINCIPLES.md) for code conventions and
[AGENTS.md](AGENTS.md) for notes aimed at coding agents.

---

*This is an independent personal project. It is not affiliated with, endorsed
by, or sponsored by Spotify. It reads only the data export you request from
Spotify yourself.*
