"""Aggregation step for core play statistics."""

from src.aggregations import Aggregator
from src.core import PipelineContext, PipelineStep


class AggregationStep(PipelineStep):
    """Compute core play aggregations and store them in context."""

    name = "aggregate"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Run core aggregation computations.

        :param context: Pipeline context with `all_plays` and `valid_plays`
        :return: Updated context with aggregation artifacts
        """
        all_plays = context.artifacts["all_plays"]
        valid_plays = context.artifacts["valid_plays"]

        aggregator = Aggregator(all_plays, valid_plays, context.config).compute_all()

        context.artifacts.update(
            {
                "aggregator": aggregator,
                "play_summary": aggregator.play_summary_df,
                "plays_per_song": aggregator.plays_per_song_df,
                "plays_per_day": aggregator.plays_per_day_df,
                "plays_per_month": aggregator.plays_per_month_df,
                "plays_per_year": aggregator.plays_per_year_df,
                "plays_per_artist": aggregator.plays_per_artist_df,
                "plays_per_artist_day": aggregator.plays_per_artist_day_df,
                "plays_per_artist_month": aggregator.plays_per_artist_month_df,
                "plays_per_artist_year": aggregator.plays_per_artist_year_df,
                "songs_per_artist": aggregator.songs_per_artist_df,
            }
        )

        return context
