"""Catalog building step."""

from src.core import PipelineContext, PipelineStep


class CatalogStep(PipelineStep):
    """Build artist catalog from aggregation artifacts."""

    name = "catalog"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Build and store artist catalog.

        :param context: Pipeline context with aggregation outputs
        :return: Updated context with artist catalog
        """
        from src.catalog import CatalogBuilder

        artist_catalog = CatalogBuilder.build_artist_catalog(
            plays_df=context.artifacts["plays_per_artist"],
            monthly_df=context.artifacts["plays_per_artist_month"],
            yearly_df=context.artifacts["plays_per_artist_year"],
            all_plays_df=context.artifacts["valid_plays"],
            songs_df=context.artifacts["songs_per_artist"],
        )

        context.artifacts["artist_catalog"] = artist_catalog
        return context
