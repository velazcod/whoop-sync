"""Pydantic models for WHOOP API responses.

These models strictly type and validate all data returned from the WHOOP API,
ensuring type safety throughout the application.

Note on IDs:
- Cycle IDs are integers
- Sleep and Workout IDs are UUIDs (strings)
- Recovery does not have its own ID, it's tied to a cycle_id

Note on score_state:
- Data may have score_state: "PENDING" before processing completes
- Consider re-syncing recent data to get updated scores
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Generic, TypeVar

from pydantic import BaseModel, Field


class ScoreState(str, Enum):
    """State of a score calculation.

    PENDING: Score is still being calculated
    SCORED: Score has been calculated and is available
    UNSCORABLE: Score cannot be calculated (insufficient data)
    """

    PENDING = "PENDING"
    SCORED = "SCORED"
    UNSCORABLE = "UNSCORABLE"


# =============================================================================
# User Models
# =============================================================================


class UserProfile(BaseModel):
    """User profile information from WHOOP.

    Attributes:
        user_id: Unique identifier for the user.
        email: User's email address.
        first_name: User's first name.
        last_name: User's last name.
    """

    user_id: int
    email: str
    first_name: str
    last_name: str


class BodyMeasurement(BaseModel):
    """User's body measurements.

    Attributes:
        height_meter: Height in meters.
        weight_kilogram: Weight in kilograms.
        max_heart_rate: Maximum heart rate in BPM.
    """

    height_meter: float
    weight_kilogram: float
    max_heart_rate: int


# =============================================================================
# Cycle Models
# =============================================================================


class CycleScore(BaseModel):
    """Score data for a physiological cycle.

    Attributes:
        strain: Day strain score (0-21 scale).
        kilojoule: Energy expenditure in kilojoules.
        average_heart_rate: Average heart rate during the cycle in BPM.
        max_heart_rate: Maximum heart rate during the cycle in BPM.
    """

    strain: float
    kilojoule: float
    average_heart_rate: int
    max_heart_rate: int


class Cycle(BaseModel):
    """A physiological cycle (typically one day).

    A cycle represents a period from wake to wake, typically spanning
    one day. It contains aggregate metrics for the period.

    Attributes:
        id: Unique cycle identifier (integer).
        user_id: ID of the user this cycle belongs to.
        created_at: When the cycle record was created.
        updated_at: When the cycle record was last updated.
        start: Start time of the cycle.
        end: End time of the cycle (None if cycle is ongoing).
        timezone_offset: Timezone offset string (e.g., "-05:00").
        score_state: State of the score calculation.
        score: Score data (None if not yet scored).
    """

    id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    start: datetime
    end: datetime | None = None
    timezone_offset: str
    score_state: ScoreState
    score: CycleScore | None = None


# =============================================================================
# Recovery Models
# =============================================================================


class RecoveryScore(BaseModel):
    """Score data for a recovery measurement.

    Attributes:
        user_calibrating: Whether the user's baseline is still calibrating.
        recovery_score: Overall recovery score (0-100).
        resting_heart_rate: Resting heart rate in BPM.
        hrv_rmssd_milli: Heart rate variability (RMSSD) in milliseconds.
        spo2_percentage: Blood oxygen saturation percentage (None if not measured).
        skin_temp_celsius: Skin temperature in Celsius (None if not measured).
    """

    user_calibrating: bool
    recovery_score: int
    resting_heart_rate: int
    hrv_rmssd_milli: float
    spo2_percentage: float | None = None
    skin_temp_celsius: float | None = None


class Recovery(BaseModel):
    """Recovery data for a cycle.

    Recovery is measured during sleep and indicates how prepared
    the body is for strain.

    Attributes:
        cycle_id: ID of the associated cycle.
        sleep_id: UUID of the associated sleep activity.
        user_id: ID of the user.
        created_at: When the recovery record was created.
        updated_at: When the recovery record was last updated.
        score_state: State of the score calculation.
        score: Recovery score data (None if not yet scored).
    """

    cycle_id: int
    sleep_id: str
    user_id: int
    created_at: datetime
    updated_at: datetime
    score_state: ScoreState
    score: RecoveryScore | None = None


# =============================================================================
# Sleep Models
# =============================================================================


class SleepStageSummary(BaseModel):
    """Summary of time spent in each sleep stage.

    All durations are in milliseconds.

    Attributes:
        total_in_bed_time_milli: Total time in bed.
        total_awake_time_milli: Total time awake while in bed.
        total_no_data_time_milli: Time with no data recorded.
        total_light_sleep_time_milli: Time in light sleep.
        total_slow_wave_sleep_time_milli: Time in deep (slow wave) sleep.
        total_rem_sleep_time_milli: Time in REM sleep.
        sleep_cycle_count: Number of complete sleep cycles.
        disturbance_count: Number of sleep disturbances.
    """

    total_in_bed_time_milli: int
    total_awake_time_milli: int
    total_no_data_time_milli: int
    total_light_sleep_time_milli: int
    total_slow_wave_sleep_time_milli: int
    total_rem_sleep_time_milli: int
    sleep_cycle_count: int
    disturbance_count: int


class SleepNeeded(BaseModel):
    """Breakdown of sleep needed.

    All durations are in milliseconds.

    Attributes:
        baseline_milli: Baseline sleep need.
        need_from_sleep_debt_milli: Additional need from accumulated sleep debt.
        need_from_recent_strain_milli: Additional need from recent strain.
        need_from_recent_nap_milli: Adjustment from recent naps (can be negative).
    """

    baseline_milli: int
    need_from_sleep_debt_milli: int
    need_from_recent_strain_milli: int
    need_from_recent_nap_milli: int


class SleepScore(BaseModel):
    """Score data for a sleep activity.

    Attributes:
        stage_summary: Breakdown of time in each sleep stage.
        sleep_needed: Breakdown of sleep needed.
        respiratory_rate: Average respiratory rate during sleep.
        sleep_performance_percentage: How well sleep need was met (0-100+).
        sleep_consistency_percentage: Consistency of sleep schedule (0-100).
        sleep_efficiency_percentage: Efficiency of time in bed (0-100).
    """

    stage_summary: SleepStageSummary
    sleep_needed: SleepNeeded
    respiratory_rate: float
    sleep_performance_percentage: float
    sleep_consistency_percentage: float
    sleep_efficiency_percentage: float


class Sleep(BaseModel):
    """A sleep activity.

    Attributes:
        id: Unique sleep identifier (UUID string).
        cycle_id: ID of the associated cycle (None if not available from API).
        v1_id: Legacy V1 activity ID.
        user_id: ID of the user.
        created_at: When the sleep record was created.
        updated_at: When the sleep record was last updated.
        start: Start time of the sleep.
        end: End time of the sleep.
        timezone_offset: Timezone offset string (e.g., "-05:00").
        nap: Whether this is a nap (True) or main sleep (False).
        score_state: State of the score calculation.
        score: Sleep score data (None if not yet scored).
    """

    id: str
    cycle_id: int | None = None
    v1_id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    start: datetime
    end: datetime
    timezone_offset: str
    nap: bool
    score_state: ScoreState
    score: SleepScore | None = None


# =============================================================================
# Workout Models
# =============================================================================


class ZoneDurations(BaseModel):
    """Time spent in each heart rate zone during a workout.

    All durations are in milliseconds.
    Zones are based on percentage of max heart rate:
    - Zone 0: Below 50%
    - Zone 1: 50-60%
    - Zone 2: 60-70%
    - Zone 3: 70-80%
    - Zone 4: 80-90%
    - Zone 5: 90-100%

    Attributes:
        zone_zero_milli: Time in zone 0.
        zone_one_milli: Time in zone 1.
        zone_two_milli: Time in zone 2.
        zone_three_milli: Time in zone 3.
        zone_four_milli: Time in zone 4.
        zone_five_milli: Time in zone 5.
    """

    zone_zero_milli: int
    zone_one_milli: int
    zone_two_milli: int
    zone_three_milli: int
    zone_four_milli: int
    zone_five_milli: int


class WorkoutScore(BaseModel):
    """Score data for a workout activity.

    Attributes:
        strain: Workout strain score (0-21 scale).
        average_heart_rate: Average heart rate during workout in BPM.
        max_heart_rate: Maximum heart rate during workout in BPM.
        kilojoule: Energy expenditure in kilojoules.
        percent_recorded: Percentage of workout with HR data recorded.
        distance_meter: Distance covered in meters (None if not applicable).
        altitude_gain_meter: Altitude gained in meters (None if not applicable).
        altitude_change_meter: Net altitude change in meters (None if not applicable).
        zone_durations: Time spent in each heart rate zone.
    """

    strain: float
    average_heart_rate: int
    max_heart_rate: int
    kilojoule: float
    percent_recorded: float
    distance_meter: float | None = None
    altitude_gain_meter: float | None = None
    altitude_change_meter: float | None = None
    zone_durations: ZoneDurations


class Workout(BaseModel):
    """A workout activity.

    Attributes:
        id: Unique workout identifier (UUID string).
        v1_id: Legacy V1 activity ID.
        user_id: ID of the user.
        created_at: When the workout record was created.
        updated_at: When the workout record was last updated.
        start: Start time of the workout.
        end: End time of the workout.
        timezone_offset: Timezone offset string (e.g., "-05:00").
        sport_id: Numeric ID of the sport type.
        sport_name: Human-readable name of the sport.
        score_state: State of the score calculation.
        score: Workout score data (None if not yet scored).
    """

    id: str
    v1_id: int
    user_id: int
    created_at: datetime
    updated_at: datetime
    start: datetime
    end: datetime
    timezone_offset: str
    sport_id: int
    sport_name: str
    score_state: ScoreState
    score: WorkoutScore | None = None


# =============================================================================
# Paginated Response Models
# =============================================================================

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated response from WHOOP API.

    Attributes:
        records: List of records in this page.
        next_token: Token to fetch the next page (None if no more pages).
    """

    records: list[T]
    next_token: str | None = Field(default=None)


# Type aliases for convenience
CycleCollection = PaginatedResponse[Cycle]
RecoveryCollection = PaginatedResponse[Recovery]
SleepCollection = PaginatedResponse[Sleep]
WorkoutCollection = PaginatedResponse[Workout]


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Enums
    "ScoreState",
    # User models
    "UserProfile",
    "BodyMeasurement",
    # Cycle models
    "CycleScore",
    "Cycle",
    # Recovery models
    "RecoveryScore",
    "Recovery",
    # Sleep models
    "SleepStageSummary",
    "SleepNeeded",
    "SleepScore",
    "Sleep",
    # Workout models
    "ZoneDurations",
    "WorkoutScore",
    "Workout",
    # Paginated responses
    "PaginatedResponse",
    "CycleCollection",
    "RecoveryCollection",
    "SleepCollection",
    "WorkoutCollection",
]
