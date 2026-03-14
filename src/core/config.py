"""Typed configuration model for pipeline toggles."""

from dataclasses import dataclass


@dataclass
class PipelineConfig:
    """Typed pipeline toggle configuration."""

    adjust_timezone: bool = False
    include_featured_artists: bool = False
    include_remix_artists: bool = False
    calculate_remix_data: bool = False

    def get(self, key: str, default: bool | None = None) -> bool | None:
        """Dictionary-like getter for backwards compatibility.

        :param key: Config key name
        :param default: Default value if key does not exist
        :return: Config value or default
        """
        return getattr(self, key, default)

    def as_dict(self) -> dict[str, bool]:
        """Serialize config to plain dictionary."""
        return {
            "adjust_timezone": self.adjust_timezone,
            "include_featured_artists": self.include_featured_artists,
            "include_remix_artists": self.include_remix_artists,
            "calculate_remix_data": self.calculate_remix_data,
        }
