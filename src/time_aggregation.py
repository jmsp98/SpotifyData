import logging
from typing import Optional

import pandas as pd
import pycountry
import pytz
import numpy as np

logger = logging.getLogger(__name__)

class TimeAggregator:
	"""Compute average daily listening time by hour for each month using local time.
	
	Calculates how many minutes per day on average are spent listening during each
	hour of the day, broken down by month.
	"""

	def __init__(self, df: pd.DataFrame, config: dict = None):
		self.df = df.copy()
		self._config = config or {}
		
		# Single output aggregation
		self._listeningpattern_hourly = None
		self._listeningpattern_daily = None

	def _get_main_timezone_for_country(self, code: Optional[str]) -> Optional[str]:
		"""Return a representative timezone for a given ISO Alpha-2 country code.

		- Handles Spotify special cases: "ZZ", "Unknown", None → None
		- Falls back to None if country is not found or has no timezones.
		- For multi-timezone countries, returns the first timezone from pytz.
		"""
		if code in ("ZZ", "Unknown", None):
			return None

		try:
			country = pycountry.countries.get(alpha_2=code)
			if not country:
				return None
		except Exception:
			return None

		tz_list = pytz.country_timezones.get(code.lower(), [])
		return tz_list[0] if tz_list else None

	def compute_listeningpattern_hourly(self):
		"""Compute average daily listening minutes per hour for each month.
		
		For each play:
		1. Optionally convert to local time based on country timezone (if adjust_timezone=1)
		2. Calculate minutes listened during each hour
		3. Aggregate by (month, date, hour) to get daily totals
		4. Average across all days in each month
		
		Returns DataFrame with columns: month, time_of_day, avg_minutes_listened
		"""
		df = self.df.copy()
		
		# Check if timezone adjustment is enabled
		adjust_timezone = self._config.get("adjust_timezone", 0)
		
		# Localize timestamps to UTC
		ts_utc = df["timestamp"].dt.tz_localize("UTC")
		
		if adjust_timezone == 1:
			# Map country code → representative timezone
			df["country_tz"] = df["country"].map(self._get_main_timezone_for_country)
			
			# Convert to local time based on country timezone
			local_times = []
			for ts, tz in zip(ts_utc, df["country_tz"]):
				try:
					if pd.isna(tz):
						local_dt = ts
					else:
						local_dt = ts.tz_convert(tz)
				except Exception:
					local_dt = ts
				local_times.append(local_dt)
			
			df["local_timestamp"] = pd.Series(local_times, index=df.index)
		else:
			# Use UTC time directly without timezone conversion
			df["local_timestamp"] = ts_utc
		
		# Build records of (month, date, hour, minutes_listened)
		listening_records = []
		
		for idx, row in df.iterrows():
			start_time = row["local_timestamp"]
			duration_ms = row["msPlayed"]
			duration_minutes = duration_ms / 60000  # Keep as float for accuracy
			
			start_hour = start_time.hour
			start_minute = start_time.minute
			month_str = f"{start_time.year:04d}-{start_time.month:02d}"
			date = start_time.date()
			
			# Calculate how many minutes fall into each hour
			remaining_minutes = duration_minutes
			current_hour = start_hour
			minutes_into_hour = start_minute
			
			while remaining_minutes > 0:
				# Minutes left in current hour
				minutes_left_in_hour = 60 - minutes_into_hour
				minutes_in_this_hour = min(remaining_minutes, minutes_left_in_hour)
				
				listening_records.append({
					"month": month_str,
					"date": date,
					"hour": current_hour,
					"minutes_listened": minutes_in_this_hour
				})
				
				remaining_minutes -= minutes_in_this_hour
				current_hour = (current_hour + 1) % 24
				minutes_into_hour = 0
		
		# Create DataFrame from records
		listening_df = pd.DataFrame(listening_records)
		
		# Get all unique months in the dataset
		all_months = sorted(df["local_timestamp"].apply(
			lambda ts: f"{ts.year:04d}-{ts.month:02d}"
		).unique())
		
		# Create complete grid: all months × all 24 hours
		complete_grid = []
		for month in all_months:
			for hour in range(24):
				complete_grid.append({
					"month": month,
					"hour": hour,
					"time_of_day": f"{hour:02d}:00"
				})
		complete_df = pd.DataFrame(complete_grid)
		
		# Sum by (month, date, hour) to get daily totals
		daily_totals = (
			listening_df.groupby(["month", "date", "hour"])["minutes_listened"]
			.sum()
			.reset_index()
		)
		
		# Count days per month for averaging
		days_per_month = daily_totals.groupby("month")["date"].nunique().to_dict()
		
		# Average by (month, hour)
		distribution = (
			daily_totals.groupby(["month", "hour"])["minutes_listened"]
			.sum()
			.reset_index()
		)
		
		# Calculate average by dividing by number of days in month
		distribution["avg_minutes_listened"] = distribution.apply(
			lambda row: row["minutes_listened"] / days_per_month[row["month"]], 
			axis=1
		)
		
		# Merge with complete grid to fill in missing hours with 0
		complete_distribution = complete_df.merge(
			distribution[["month", "hour", "avg_minutes_listened"]],
			on=["month", "hour"],
			how="left"
		)
		
		# Fill missing values with 0
		complete_distribution["avg_minutes_listened"] = complete_distribution["avg_minutes_listened"].fillna(0)
		
		# Keep only needed columns and sort
		final_distribution = complete_distribution[["month", "time_of_day", "avg_minutes_listened"]].sort_values(
			["month", "time_of_day"]
		).reset_index(drop=True)
		
		self._listeningpattern_hourly = final_distribution
		return self
	def compute_listeningpattern_daily(self):
		"""Compute total hours listened for each day.
		
		For each play:
		1. Optionally convert to local time based on country timezone (if adjust_timezone=1)
		2. Calculate total time listened on each date
		3. Fill in missing dates with 0
		
		Returns DataFrame with columns: date, hours_listened
		"""
		df = self.df.copy()
		
		# Check if timezone adjustment is enabled
		adjust_timezone = self._config.get("adjust_timezone", 0)
		
		# Localize timestamps to UTC
		ts_utc = df["timestamp"].dt.tz_localize("UTC")
		
		if adjust_timezone == 1:
			# Map country code → representative timezone
			df["country_tz"] = df["country"].map(self._get_main_timezone_for_country)
			
			# Convert to local time based on country timezone and remove timezone info
			local_times = []
			for ts, tz in zip(ts_utc, df["country_tz"]):
				try:
					if pd.isna(tz):
						local_dt = ts.tz_localize(None)
					else:
						local_dt = ts.tz_convert(tz).tz_localize(None)
				except Exception:
					local_dt = ts.tz_localize(None) if hasattr(ts, 'tz_localize') else ts
				local_times.append(local_dt)
			
			df["local_timestamp"] = pd.DatetimeIndex(local_times)
		else:
			# Use UTC time directly without timezone conversion
			df["local_timestamp"] = ts_utc.tz_localize(None)
		
		# Extract date and convert milliseconds to hours
		df["date"] = df["local_timestamp"].dt.date
		df["hours_listened"] = df["msPlayed"] / (1000 * 60 * 60)
		
		# Aggregate by date
		daily_totals = (
			df.groupby("date")["hours_listened"]
			.sum()
			.reset_index()
		)
		
		# Create complete date range
		min_date = daily_totals["date"].min()
		max_date = daily_totals["date"].max()
		all_dates = pd.date_range(start=min_date, end=max_date, freq='D').date
		complete_dates = pd.DataFrame({"date": all_dates})
		
		# Merge with complete date range to fill in missing dates
		complete_daily = complete_dates.merge(
			daily_totals,
			on="date",
			how="left"
		)
		
		# Fill missing values with 0
		complete_daily["hours_listened"] = complete_daily["hours_listened"].fillna(0)
		
		# Sort by date
		complete_daily = complete_daily.sort_values("date").reset_index(drop=True)
		
		self._listeningpattern_daily = complete_daily
		return self
