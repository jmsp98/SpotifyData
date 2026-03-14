"""Compatibility facade for Spotify plotting classes.

This module re-exports plotter classes from smaller modules to preserve existing
imports such as `from src.plotting import HeatmapPlotter`.
"""

from src.plotting_base import (
    GenericPlotter,
    ListeningPatternPlotter,
    DailyPatternPlotter,
    WeeklyPatternPlotter,
)
from src.plotting_topn import BarchartPlotter, HeatmapPlotter
from src.plotting_calendar import CalendarPlotter

__all__ = [
    "GenericPlotter",
    "ListeningPatternPlotter",
    "DailyPatternPlotter",
    "WeeklyPatternPlotter",
    "BarchartPlotter",
    "HeatmapPlotter",
    "CalendarPlotter",
]
