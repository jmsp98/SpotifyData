#!/usr/bin/env python
"""Quick test of the catalog functionality."""

from src.pipeline.runner import RunPipeline

# Run pipeline to build catalog
pipeline = RunPipeline()
pipeline.load()
pipeline.aggregate()

# Get the artist catalog
catalog = pipeline._artist_catalog

print(f"Total artists in catalog: {len(catalog)}")
print()

# Get top 10 artists
print("Top 10 Artists Overall:")
for i, artist in enumerate(catalog.top_artists(10), 1):
    print(
        f"{i}. {artist.name}: {artist.total_plays} plays, {artist.total_hours:.1f} hours"
    )
    print(
        f"   Main: {artist.main_percentage:.1f}%, Featured: {artist.featured_percentage:.1f}%, Remix: {artist.remix_percentage:.1f}%"
    )
    print(
        f"   Top song: {artist.get_top_songs(1)[0] if artist.get_top_songs(1) else 'N/A'}"
    )
print()

# Get specific artist details
artist = catalog.get("BICEP")
if artist:
    print(f"Artist Spotlight: {artist.name}")
    print(f"  Total plays: {artist.total_plays}")
    print(f"  Total hours: {artist.total_hours:.1f}")
    print(f"  Overall rank: #{artist.overall_rank}")
    print(f"  Days active: {artist.days_active}")
    print(f"  Listening intensity: {artist.listening_intensity:.1f} plays/day")
    print(f"  First play: {artist.first_play}")
    print(f"  Last play: {artist.last_play}")
    print(f"  Unique songs: {artist.unique_songs}")
    print()
    print(f"  Top 3 songs:")
    for track, artist_display, plays in artist.get_top_songs(3):
        print(f"    - {track} ({plays} plays)")
    print()

    # Rank progression
    rank_prog = catalog.rank_progression("BICEP", granularity="year")
    if rank_prog:
        print(f"  Yearly rank progression:")
        for year, rank in rank_prog:
            if rank is not None:
                stats = artist.yearly_stats.get(int(year))
                unique = stats.unique_songs if stats else 0
                print(f"    {year}: #{rank} ({unique} unique songs)")
            else:
                print(f"    {year}: -")
                print(f"    {year}: No plays")
print()

# Top artists in a specific year
print("Top 5 Artists in 2023:")
for i, artist in enumerate(catalog.top_artists(5, year=2023), 1):
    year_stats = artist.yearly_stats.get(2023)
    if year_stats:
        print(f"{i}. {artist.name}: {year_stats.plays} plays (rank #{year_stats.rank})")
