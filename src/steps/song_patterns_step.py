"""Song listening pattern step."""

from src.core import PipelineContext, PipelineStep
from src.listeningpattern_song import compute_song_listening_patterns


class SongPatternsStep(PipelineStep):
    """Compute song listening pattern outputs."""

    name = "song_patterns"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Compute and store song listening pattern outputs.

        :param context: Pipeline context with `all_plays`
        :return: Updated context with song pattern artifacts
        """
        per_song, overall, length = compute_song_listening_patterns(
            context.artifacts["all_plays"]
        )

        context.artifacts["song_listening_per_song"] = per_song
        context.artifacts["song_listening_overall"] = overall
        context.artifacts["song_listening_length"] = length

        return context
