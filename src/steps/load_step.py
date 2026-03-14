"""Load step for the Spotify data pipeline."""

from src.core import PipelineContext, PipelineStep
from src.loader import Loader
from src.preprocessor import DataPreprocessor


class LoadStep(PipelineStep):
    """Load raw records and preprocess listening plays."""

    name = "load"

    def run(self, context: PipelineContext) -> PipelineContext:
        """Load configuration and raw data, then preprocess plays.

        :param context: Pipeline context to update
        :return: Updated context
        """
        loader = Loader()
        loader.load_config()
        loader.load()

        preprocessor = DataPreprocessor(config=loader.config)
        preprocessor.process(loader.raw_dataframe)

        context.config = loader.config
        context.artifacts["loader"] = loader
        context.artifacts["preprocessor"] = preprocessor
        context.artifacts["raw_records"] = loader.raw_records
        context.artifacts["all_plays"] = preprocessor.all_plays
        context.artifacts["valid_plays"] = preprocessor.valid_plays

        return context
