"""Time aggregation step for listening patterns."""

from src.core import PipelineContext, PipelineStep
from src.time_aggregation import TimeAggregator


class TimeAggregationStep(PipelineStep):
    """Compute hourly and daily listening pattern aggregations."""

    name = "time_aggregation"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Compute and store time-based aggregations.

        :param context: Pipeline context with `all_plays`
        :return: Updated context with time aggregation artifacts
        """
        time_aggregator = TimeAggregator(
            context.artifacts["all_plays"], config=context.config
        )
        time_aggregator.compute_listeningpattern_hourly()
        time_aggregator.compute_listeningpattern_daily()

        context.artifacts["time_aggregator"] = time_aggregator
        context.artifacts["listeningpattern_hourly"] = (
            time_aggregator.listeningpattern_hourly
        )
        context.artifacts["listeningpattern_daily"] = (
            time_aggregator.listeningpattern_daily
        )

        return context
