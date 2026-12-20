"""Per-dashboard cache of read-only derived period data."""

from collections import OrderedDict
from threading import Lock

from src.pipeline.period import get_period_bounds, select_period


class PeriodCache:
    """Share bounded period calculations without retaining browser selections.

    Cached frames are read-only to consumers for the lifetime of the dashboard.

    :param data: All-time pipeline outputs, treated as immutable
    :param maxsize: Maximum number of bounded period results to retain
    """

    def __init__(self, data: dict, maxsize: int = 4) -> None:
        if maxsize < 1:
            raise ValueError("Cache size must be positive")
        self._data = data
        self._maxsize = maxsize
        self._entries = OrderedDict()
        self._lock = Lock()

    def select(
        self,
        period: str,
        *,
        year: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        """Return period data, sharing frames which callers must not mutate.

        :param period: All, rolling, year or custom selection
        :param year: Year for a year selection
        :param start_date: Inclusive custom start date
        :param end_date: Inclusive custom end date
        :return: Shallow dictionary copy of the selected data
        """
        bounds = get_period_bounds(
            period, year=year, start_date=start_date, end_date=end_date
        )
        if bounds is None:
            return self._data.copy()
        start, end = bounds
        key = (period, start, end)
        with self._lock:
            if key not in self._entries:
                self._entries[key] = select_period(
                    self._data,
                    period,
                    year=year if period == "year" else None,
                    start_date=start.date().isoformat() if period == "custom" else None,
                    end_date=end.date().isoformat() if period == "custom" else None,
                    today=end.date() if period == "rolling" else None,
                )
                if len(self._entries) > self._maxsize:
                    self._entries.popitem(last=False)
            self._entries.move_to_end(key)
            return self._entries[key].copy()
