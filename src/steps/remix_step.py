"""Remix computation step."""

from src.constants import MIN_PLAYS
from src.core import PipelineContext, PipelineStep
from src.remix import Remixer


class RemixStep(PipelineStep):
    """Compute remix artifacts from valid plays."""

    name = "remix"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Compute remix matches, filtered rows, and summary plays.

        :param context: Pipeline context with `valid_plays`
        :return: Updated context with remix artifacts
        """
        remixer = Remixer()
        remixer.compute_matches(context.artifacts["valid_plays"])
        remixer.compute_filtered_out(context.artifacts["valid_plays"])
        remixer.compute_plays(min_plays=MIN_PLAYS)

        context.artifacts["remixer"] = remixer
        context.artifacts["remix_matches"] = remixer.remix_matches
        context.artifacts["remix_filtered_out"] = remixer.remix_filtered_out
        context.artifacts["remix_plays"] = remixer.remix_plays_df

        return context
