"""SyncManager for synchronizing WHOOP data to local database.

This module provides the SyncManager class which orchestrates fetching data
from the WHOOP API and storing it in the local SQLite database. It handles
rate limiting, pagination (via the client), and data upserts.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, TypeVar

from whoop_sync.core.client import APIError, WhoopSyncClient
from whoop_sync.localdb.database import Database
from whoop_sync.localdb.schema import (
    METRIC_TYPE_BODY_MEASUREMENT,
    METRIC_TYPE_CYCLE,
    METRIC_TYPE_RECOVERY,
    METRIC_TYPE_SLEEP,
    METRIC_TYPE_USER,
    METRIC_TYPE_WORKOUT,
    TABLE_BODY_MEASUREMENTS,
    TABLE_CYCLES,
    TABLE_RECOVERIES,
    TABLE_SLEEPS,
    TABLE_USERS,
    TABLE_WORKOUTS,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


class MetricType(str, Enum):
    """Enumeration of available metric types for synchronization."""

    USER = METRIC_TYPE_USER
    BODY_MEASUREMENT = METRIC_TYPE_BODY_MEASUREMENT
    CYCLE = METRIC_TYPE_CYCLE
    RECOVERY = METRIC_TYPE_RECOVERY
    SLEEP = METRIC_TYPE_SLEEP
    WORKOUT = METRIC_TYPE_WORKOUT


class SyncManager:
    """Manager for synchronizing WHOOP data to local database.

    Attributes:
        client: The WhoopSyncClient instance to use for API requests.
        db: The Database instance to use for storage.
    """

    def __init__(self, client: WhoopSyncClient, db: Database) -> None:
        """Initialize the SyncManager.

        Args:
            client: Authenticated WhoopSyncClient.
            db: Database instance.
        """
        self.client = client
        self.db = db

    async def sync_all(
        self,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
    ) -> dict[str, int]:
        """Sync all metric types.

        Args:
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).

        Returns:
            Dictionary mapping metric type to number of records synced.
        """
        results: dict[str, int] = {}

        # User profile and body measurements don't use date range
        results[MetricType.USER] = await self.sync_metric(MetricType.USER)
        results[MetricType.BODY_MEASUREMENT] = await self.sync_metric(
            MetricType.BODY_MEASUREMENT
        )

        # Collections use date range
        for metric in [
            MetricType.CYCLE,
            MetricType.RECOVERY,
            MetricType.SLEEP,
            MetricType.WORKOUT,
        ]:
            results[metric] = await self.sync_metric(metric, start, end)

        return results

    async def sync_recent(self, days: int = 7) -> dict[str, int]:
        """Sync data for the recent N days.

        Args:
            days: Number of days to look back.

        Returns:
            Dictionary mapping metric type to number of records synced.
        """
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=days)
        return await self.sync_all(start=start, end=end)

    async def sync_metric(
        self,
        metric_type: MetricType | str,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
    ) -> int:
        """Sync a specific metric type.

        Args:
            metric_type: The type of metric to sync.
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).

        Returns:
            Number of records synced.

        Raises:
            ValueError: If an invalid metric type is provided.
            APIError: If API request fails after retries.
        """
        metric_type = MetricType(metric_type)
        logger.info(f"Syncing {metric_type.value}...")

        try:
            if metric_type == MetricType.USER:
                return await self._sync_user()
            elif metric_type == MetricType.BODY_MEASUREMENT:
                return await self._sync_body_measurement()
            elif metric_type == MetricType.CYCLE:
                return await self._sync_cycles(start, end)
            elif metric_type == MetricType.RECOVERY:
                return await self._sync_recoveries(start, end)
            elif metric_type == MetricType.SLEEP:
                return await self._sync_sleeps(start, end)
            elif metric_type == MetricType.WORKOUT:
                return await self._sync_workouts(start, end)
            else:
                raise ValueError(f"Unsupported metric type: {metric_type}")
        except Exception as e:
            logger.error(f"Failed to sync {metric_type.value}: {e}")
            raise

    async def _execute_with_retry(self, coro_func: Callable[..., Coroutine[Any, Any, T]], *args: Any, **kwargs: Any) -> T:
        """Execute a coroutine with exponential backoff for rate limits.

        Args:
            coro_func: Async function to execute.
            *args: Arguments for the function.
            **kwargs: Keyword arguments for the function.

        Returns:
            Result of the coroutine.

        Raises:
            APIError: If max retries reached or non-retriable error.
        """
        retries = 0
        max_retries = 5
        base_delay = 1.0

        while True:
            try:
                return await coro_func(*args, **kwargs)
            except APIError as e:
                # Check for 429 Too Many Requests
                if e.status_code == 429:
                    if retries >= max_retries:
                        logger.error(f"Max retries ({max_retries}) reached for rate limit.")
                        raise

                    delay = min(60.0, base_delay * (2 ** retries))
                    logger.warning(
                        f"Rate limited (429). Retrying in {delay:.2f}s... (Attempt {retries + 1}/{max_retries})"
                    )
                    await asyncio.sleep(delay)
                    retries += 1
                else:
                    raise

    # =========================================================================
    # Individual Sync Handlers
    # =========================================================================

    async def _sync_user(self) -> int:
        """Sync user profile data."""
        profile = await self._execute_with_retry(self.client.get_profile)

        now = datetime.now(timezone.utc)

        async with self.db.transaction():
            await self.db.execute(
                f"""
                INSERT INTO {TABLE_USERS}
                    (user_id, email, first_name, last_name, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    email=excluded.email,
                    first_name=excluded.first_name,
                    last_name=excluded.last_name,
                    updated_at=excluded.updated_at
                """,
                (
                    profile.user_id,
                    profile.email,
                    profile.first_name,
                    profile.last_name,
                    now,
                ),
            )

            await self.db.update_sync_status(
                metric_type=MetricType.USER.value,
                last_record_updated_at=now,
                records_synced=1,
            )

        return 1

    async def _sync_body_measurement(self) -> int:
        """Sync body measurement data."""
        # Get user ID first
        profile = await self._execute_with_retry(self.client.get_profile)
        measurements = await self._execute_with_retry(self.client.get_body_measurement)

        now = datetime.now(timezone.utc)

        async with self.db.transaction():
            await self.db.execute(
                f"""
                INSERT INTO {TABLE_BODY_MEASUREMENTS}
                    (user_id, height_meter, weight_kilogram, max_heart_rate, recorded_at, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.user_id,
                    measurements.height_meter,
                    measurements.weight_kilogram,
                    measurements.max_heart_rate,
                    now,  # recorded_at
                    now,  # created_at
                ),
            )

            await self.db.update_sync_status(
                metric_type=MetricType.BODY_MEASUREMENT.value,
                last_record_updated_at=now,
                records_synced=1,
            )

        return 1

    async def _sync_cycles(
        self,
        start: str | datetime | None,
        end: str | datetime | None,
    ) -> int:
        """Sync cycle data."""
        cycles = await self._execute_with_retry(self.client.get_cycles, start=start, end=end)

        if not cycles:
            return 0

        last_updated = max(c.updated_at for c in cycles)

        async with self.db.transaction():
            for c in cycles:
                # Prepare optional score fields
                strain = None
                kilojoule = None
                avg_hr = None
                max_hr = None

                if c.score:
                    strain = c.score.strain
                    kilojoule = c.score.kilojoule
                    avg_hr = c.score.average_heart_rate
                    max_hr = c.score.max_heart_rate

                await self.db.execute(
                    f"""
                    INSERT INTO {TABLE_CYCLES} (
                        id, user_id, created_at, updated_at, start, end,
                        timezone_offset, score_state,
                        strain, kilojoule, average_heart_rate, max_heart_rate
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        updated_at=excluded.updated_at,
                        start=excluded.start,
                        end=excluded.end,
                        timezone_offset=excluded.timezone_offset,
                        score_state=excluded.score_state,
                        strain=excluded.strain,
                        kilojoule=excluded.kilojoule,
                        average_heart_rate=excluded.average_heart_rate,
                        max_heart_rate=excluded.max_heart_rate
                    """,
                    (
                        c.id,
                        c.user_id,
                        c.created_at,
                        c.updated_at,
                        c.start,
                        c.end,
                        c.timezone_offset,
                        c.score_state.value,
                        strain,
                        kilojoule,
                        avg_hr,
                        max_hr,
                    ),
                )

            await self.db.update_sync_status(
                metric_type=MetricType.CYCLE.value,
                last_record_updated_at=last_updated,
                records_synced=len(cycles),
            )

        return len(cycles)

    async def _sync_recoveries(
        self,
        start: str | datetime | None,
        end: str | datetime | None,
    ) -> int:
        """Sync recovery data."""
        recoveries = await self._execute_with_retry(
            self.client.get_recoveries, start=start, end=end
        )

        if not recoveries:
            return 0

        last_updated = max(r.updated_at for r in recoveries)

        async with self.db.transaction():
            for r in recoveries:
                # Prepare optional score fields
                user_calibrating = None
                recovery_score = None
                resting_hr = None
                hrv_rmssd = None
                spo2 = None
                skin_temp = None

                if r.score:
                    user_calibrating = r.score.user_calibrating
                    recovery_score = r.score.recovery_score
                    resting_hr = r.score.resting_heart_rate
                    hrv_rmssd = r.score.hrv_rmssd_milli
                    spo2 = r.score.spo2_percentage
                    skin_temp = r.score.skin_temp_celsius

                await self.db.execute(
                    f"""
                    INSERT INTO {TABLE_RECOVERIES} (
                        cycle_id, sleep_id, user_id, created_at, updated_at,
                        score_state, user_calibrating, recovery_score,
                        resting_heart_rate, hrv_rmssd_milli, spo2_percentage,
                        skin_temp_celsius
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(cycle_id) DO UPDATE SET
                        sleep_id=excluded.sleep_id,
                        updated_at=excluded.updated_at,
                        score_state=excluded.score_state,
                        user_calibrating=excluded.user_calibrating,
                        recovery_score=excluded.recovery_score,
                        resting_heart_rate=excluded.resting_heart_rate,
                        hrv_rmssd_milli=excluded.hrv_rmssd_milli,
                        spo2_percentage=excluded.spo2_percentage,
                        skin_temp_celsius=excluded.skin_temp_celsius
                    """,
                    (
                        r.cycle_id,
                        r.sleep_id,
                        r.user_id,
                        r.created_at,
                        r.updated_at,
                        r.score_state.value,
                        user_calibrating,
                        recovery_score,
                        resting_hr,
                        hrv_rmssd,
                        spo2,
                        skin_temp,
                    ),
                )

            await self.db.update_sync_status(
                metric_type=MetricType.RECOVERY.value,
                last_record_updated_at=last_updated,
                records_synced=len(recoveries),
            )

        return len(recoveries)

    async def _sync_sleeps(
        self,
        start: str | datetime | None,
        end: str | datetime | None,
    ) -> int:
        """Sync sleep data."""
        sleeps = await self._execute_with_retry(self.client.get_sleeps, start=start, end=end)

        if not sleeps:
            return 0

        last_updated = max(s.updated_at for s in sleeps)

        async with self.db.transaction():
            for s in sleeps:
                # Prepare score fields
                respiratory_rate = None
                perf_pct = None
                consistency_pct = None
                efficiency_pct = None

                # SleepStageSummary fields
                total_bed = None
                total_awake = None
                total_no_data = None
                total_light = None
                total_slow = None
                total_rem = None
                cycle_count = None
                disturb_count = None

                # SleepNeeded fields
                baseline = None
                need_debt = None
                need_strain = None
                need_nap = None

                if s.score:
                    respiratory_rate = s.score.respiratory_rate
                    perf_pct = s.score.sleep_performance_percentage
                    consistency_pct = s.score.sleep_consistency_percentage
                    efficiency_pct = s.score.sleep_efficiency_percentage

                    if s.score.stage_summary:
                        ss = s.score.stage_summary
                        total_bed = ss.total_in_bed_time_milli
                        total_awake = ss.total_awake_time_milli
                        total_no_data = ss.total_no_data_time_milli
                        total_light = ss.total_light_sleep_time_milli
                        total_slow = ss.total_slow_wave_sleep_time_milli
                        total_rem = ss.total_rem_sleep_time_milli
                        cycle_count = ss.sleep_cycle_count
                        disturb_count = ss.disturbance_count

                    if s.score.sleep_needed:
                        sn = s.score.sleep_needed
                        baseline = sn.baseline_milli
                        need_debt = sn.need_from_sleep_debt_milli
                        need_strain = sn.need_from_recent_strain_milli
                        need_nap = sn.need_from_recent_nap_milli

                await self.db.execute(
                    f"""
                    INSERT INTO {TABLE_SLEEPS} (
                        id, cycle_id, v1_id, user_id, created_at, updated_at,
                        start, end, timezone_offset, nap, score_state,
                        respiratory_rate, sleep_performance_percentage,
                        sleep_consistency_percentage, sleep_efficiency_percentage,
                        total_in_bed_time_milli, total_awake_time_milli,
                        total_no_data_time_milli, total_light_sleep_time_milli,
                        total_slow_wave_sleep_time_milli, total_rem_sleep_time_milli,
                        sleep_cycle_count, disturbance_count,
                        baseline_milli, need_from_sleep_debt_milli,
                        need_from_recent_strain_milli, need_from_recent_nap_milli
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        cycle_id=excluded.cycle_id,
                        v1_id=excluded.v1_id,
                        updated_at=excluded.updated_at,
                        start=excluded.start,
                        end=excluded.end,
                        timezone_offset=excluded.timezone_offset,
                        nap=excluded.nap,
                        score_state=excluded.score_state,
                        respiratory_rate=excluded.respiratory_rate,
                        sleep_performance_percentage=excluded.sleep_performance_percentage,
                        sleep_consistency_percentage=excluded.sleep_consistency_percentage,
                        sleep_efficiency_percentage=excluded.sleep_efficiency_percentage,
                        total_in_bed_time_milli=excluded.total_in_bed_time_milli,
                        total_awake_time_milli=excluded.total_awake_time_milli,
                        total_no_data_time_milli=excluded.total_no_data_time_milli,
                        total_light_sleep_time_milli=excluded.total_light_sleep_time_milli,
                        total_slow_wave_sleep_time_milli=excluded.total_slow_wave_sleep_time_milli,
                        total_rem_sleep_time_milli=excluded.total_rem_sleep_time_milli,
                        sleep_cycle_count=excluded.sleep_cycle_count,
                        disturbance_count=excluded.disturbance_count,
                        baseline_milli=excluded.baseline_milli,
                        need_from_sleep_debt_milli=excluded.need_from_sleep_debt_milli,
                        need_from_recent_strain_milli=excluded.need_from_recent_strain_milli,
                        need_from_recent_nap_milli=excluded.need_from_recent_nap_milli
                    """,
                    (
                        s.id,
                        s.cycle_id,
                        s.v1_id,
                        s.user_id,
                        s.created_at,
                        s.updated_at,
                        s.start,
                        s.end,
                        s.timezone_offset,
                        s.nap,
                        s.score_state.value,
                        respiratory_rate,
                        perf_pct,
                        consistency_pct,
                        efficiency_pct,
                        total_bed,
                        total_awake,
                        total_no_data,
                        total_light,
                        total_slow,
                        total_rem,
                        cycle_count,
                        disturb_count,
                        baseline,
                        need_debt,
                        need_strain,
                        need_nap,
                    ),
                )

            await self.db.update_sync_status(
                metric_type=MetricType.SLEEP.value,
                last_record_updated_at=last_updated,
                records_synced=len(sleeps),
            )

        return len(sleeps)

    async def _sync_workouts(
        self,
        start: str | datetime | None,
        end: str | datetime | None,
    ) -> int:
        """Sync workout data."""
        workouts = await self._execute_with_retry(
            self.client.get_workouts, start=start, end=end
        )

        if not workouts:
            return 0

        last_updated = max(w.updated_at for w in workouts)

        async with self.db.transaction():
            for w in workouts:
                # Prepare score fields
                strain = None
                avg_hr = None
                max_hr = None
                kilojoule = None
                pct_recorded = None
                dist = None
                alt_gain = None
                alt_change = None

                # ZoneDurations fields
                z0 = None
                z1 = None
                z2 = None
                z3 = None
                z4 = None
                z5 = None

                if w.score:
                    strain = w.score.strain
                    avg_hr = w.score.average_heart_rate
                    max_hr = w.score.max_heart_rate
                    kilojoule = w.score.kilojoule
                    pct_recorded = w.score.percent_recorded
                    dist = w.score.distance_meter
                    alt_gain = w.score.altitude_gain_meter
                    alt_change = w.score.altitude_change_meter

                    if w.score.zone_durations:
                        zd = w.score.zone_durations
                        z0 = zd.zone_zero_milli
                        z1 = zd.zone_one_milli
                        z2 = zd.zone_two_milli
                        z3 = zd.zone_three_milli
                        z4 = zd.zone_four_milli
                        z5 = zd.zone_five_milli

                await self.db.execute(
                    f"""
                    INSERT INTO {TABLE_WORKOUTS} (
                        id, v1_id, user_id, created_at, updated_at,
                        start, end, timezone_offset, sport_id, sport_name,
                        score_state, strain, average_heart_rate, max_heart_rate,
                        kilojoule, percent_recorded, distance_meter,
                        altitude_gain_meter, altitude_change_meter,
                        zone_zero_milli, zone_one_milli, zone_two_milli,
                        zone_three_milli, zone_four_milli, zone_five_milli
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        v1_id=excluded.v1_id,
                        updated_at=excluded.updated_at,
                        start=excluded.start,
                        end=excluded.end,
                        timezone_offset=excluded.timezone_offset,
                        sport_id=excluded.sport_id,
                        sport_name=excluded.sport_name,
                        score_state=excluded.score_state,
                        strain=excluded.strain,
                        average_heart_rate=excluded.average_heart_rate,
                        max_heart_rate=excluded.max_heart_rate,
                        kilojoule=excluded.kilojoule,
                        percent_recorded=excluded.percent_recorded,
                        distance_meter=excluded.distance_meter,
                        altitude_gain_meter=excluded.altitude_gain_meter,
                        altitude_change_meter=excluded.altitude_change_meter,
                        zone_zero_milli=excluded.zone_zero_milli,
                        zone_one_milli=excluded.zone_one_milli,
                        zone_two_milli=excluded.zone_two_milli,
                        zone_three_milli=excluded.zone_three_milli,
                        zone_four_milli=excluded.zone_four_milli,
                        zone_five_milli=excluded.zone_five_milli
                    """,
                    (
                        w.id,
                        w.v1_id,
                        w.user_id,
                        w.created_at,
                        w.updated_at,
                        w.start,
                        w.end,
                        w.timezone_offset,
                        w.sport_id,
                        w.sport_name,
                        w.score_state.value,
                        strain,
                        avg_hr,
                        max_hr,
                        kilojoule,
                        pct_recorded,
                        dist,
                        alt_gain,
                        alt_change,
                        z0,
                        z1,
                        z2,
                        z3,
                        z4,
                        z5,
                    ),
                )

            await self.db.update_sync_status(
                metric_type=MetricType.WORKOUT.value,
                last_record_updated_at=last_updated,
                records_synced=len(workouts),
            )

        return len(workouts)
