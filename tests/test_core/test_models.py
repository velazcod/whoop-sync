"""Tests for whoop_sync.core.models module.

Tests validate that Pydantic models correctly parse WHOOP API response JSON,
based on the official WHOOP API documentation sample responses.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from whoop_sync.core.models import (
    BodyMeasurement,
    Cycle,
    CycleScore,
    PaginatedResponse,
    Recovery,
    RecoveryScore,
    ScoreState,
    Sleep,
    SleepNeeded,
    SleepScore,
    SleepStageSummary,
    UserProfile,
    Workout,
    WorkoutScore,
    ZoneDurations,
)


class TestScoreState:
    """Tests for ScoreState enum."""

    def test_scored_value(self) -> None:
        """Test SCORED enum value."""
        assert ScoreState.SCORED.value == "SCORED"
        assert ScoreState.SCORED == "SCORED"

    def test_pending_value(self) -> None:
        """Test PENDING enum value."""
        assert ScoreState.PENDING.value == "PENDING"
        assert ScoreState.PENDING == "PENDING"

    def test_unscorable_value(self) -> None:
        """Test UNSCORABLE enum value."""
        assert ScoreState.UNSCORABLE.value == "UNSCORABLE"
        assert ScoreState.UNSCORABLE == "UNSCORABLE"


class TestUserProfile:
    """Tests for UserProfile model."""

    def test_parse_valid_response(self) -> None:
        """Test parsing a valid user profile API response."""
        data = {
            "user_id": 10129,
            "email": "jsmith123@whoop.com",
            "first_name": "John",
            "last_name": "Smith",
        }
        profile = UserProfile.model_validate(data)

        assert profile.user_id == 10129
        assert profile.email == "jsmith123@whoop.com"
        assert profile.first_name == "John"
        assert profile.last_name == "Smith"

    def test_missing_required_field(self) -> None:
        """Test that missing required fields raise ValidationError."""
        data = {
            "user_id": 10129,
            "email": "jsmith123@whoop.com",
            # missing first_name and last_name
        }
        with pytest.raises(ValidationError):
            UserProfile.model_validate(data)


class TestBodyMeasurement:
    """Tests for BodyMeasurement model."""

    def test_parse_valid_response(self) -> None:
        """Test parsing a valid body measurement API response."""
        data = {
            "height_meter": 1.8288,
            "weight_kilogram": 90.7185,
            "max_heart_rate": 200,
        }
        measurement = BodyMeasurement.model_validate(data)

        assert measurement.height_meter == 1.8288
        assert measurement.weight_kilogram == 90.7185
        assert measurement.max_heart_rate == 200

    def test_missing_required_field(self) -> None:
        """Test that missing required fields raise ValidationError."""
        data = {
            "height_meter": 1.8288,
            # missing weight_kilogram and max_heart_rate
        }
        with pytest.raises(ValidationError):
            BodyMeasurement.model_validate(data)


class TestCycleScore:
    """Tests for CycleScore model."""

    def test_parse_valid_score(self) -> None:
        """Test parsing a valid cycle score."""
        data = {
            "strain": 5.2951527,
            "kilojoule": 8288.297,
            "average_heart_rate": 68,
            "max_heart_rate": 141,
        }
        score = CycleScore.model_validate(data)

        assert score.strain == 5.2951527
        assert score.kilojoule == 8288.297
        assert score.average_heart_rate == 68
        assert score.max_heart_rate == 141


class TestCycle:
    """Tests for Cycle model."""

    def test_parse_valid_response_with_score(self) -> None:
        """Test parsing a valid cycle API response with score."""
        data = {
            "id": 93845,
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "score_state": "SCORED",
            "score": {
                "strain": 5.2951527,
                "kilojoule": 8288.297,
                "average_heart_rate": 68,
                "max_heart_rate": 141,
            },
        }
        cycle = Cycle.model_validate(data)

        assert cycle.id == 93845
        assert cycle.user_id == 10129
        assert isinstance(cycle.created_at, datetime)
        assert isinstance(cycle.updated_at, datetime)
        assert isinstance(cycle.start, datetime)
        assert isinstance(cycle.end, datetime)
        assert cycle.timezone_offset == "-05:00"
        assert cycle.score_state == ScoreState.SCORED
        assert cycle.score is not None
        assert cycle.score.strain == 5.2951527

    def test_parse_cycle_without_score(self) -> None:
        """Test parsing a cycle without a score (PENDING state)."""
        data = {
            "id": 93845,
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": None,  # Ongoing cycle
            "timezone_offset": "-05:00",
            "score_state": "PENDING",
        }
        cycle = Cycle.model_validate(data)

        assert cycle.id == 93845
        assert cycle.end is None
        assert cycle.score_state == ScoreState.PENDING
        assert cycle.score is None

    def test_parse_collection_response(self) -> None:
        """Test parsing a paginated cycle collection response."""
        data = {
            "records": [
                {
                    "id": 93845,
                    "user_id": 10129,
                    "created_at": "2022-04-24T11:25:44.774Z",
                    "updated_at": "2022-04-24T14:25:44.774Z",
                    "start": "2022-04-24T02:25:44.774Z",
                    "end": "2022-04-24T10:25:44.774Z",
                    "timezone_offset": "-05:00",
                    "score_state": "SCORED",
                    "score": {
                        "strain": 5.2951527,
                        "kilojoule": 8288.297,
                        "average_heart_rate": 68,
                        "max_heart_rate": 141,
                    },
                }
            ],
            "next_token": "MTIzOjEyMzEyMw",
        }
        response = PaginatedResponse[Cycle].model_validate(data)

        assert len(response.records) == 1
        assert response.records[0].id == 93845
        assert response.next_token == "MTIzOjEyMzEyMw"


class TestRecoveryScore:
    """Tests for RecoveryScore model."""

    def test_parse_valid_score(self) -> None:
        """Test parsing a valid recovery score."""
        data = {
            "user_calibrating": False,
            "recovery_score": 44,
            "resting_heart_rate": 64,
            "hrv_rmssd_milli": 31.813562,
            "spo2_percentage": 95.6875,
            "skin_temp_celsius": 33.7,
        }
        score = RecoveryScore.model_validate(data)

        assert score.user_calibrating is False
        assert score.recovery_score == 44
        assert score.resting_heart_rate == 64
        assert score.hrv_rmssd_milli == 31.813562
        assert score.spo2_percentage == 95.6875
        assert score.skin_temp_celsius == 33.7

    def test_parse_score_with_optional_fields_none(self) -> None:
        """Test parsing recovery score without optional fields."""
        data = {
            "user_calibrating": True,
            "recovery_score": 50,
            "resting_heart_rate": 58,
            "hrv_rmssd_milli": 45.5,
        }
        score = RecoveryScore.model_validate(data)

        assert score.spo2_percentage is None
        assert score.skin_temp_celsius is None


class TestRecovery:
    """Tests for Recovery model."""

    def test_parse_valid_response(self) -> None:
        """Test parsing a valid recovery API response."""
        data = {
            "cycle_id": 93845,
            "sleep_id": "123e4567-e89b-12d3-a456-426614174000",
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "score_state": "SCORED",
            "score": {
                "user_calibrating": False,
                "recovery_score": 44,
                "resting_heart_rate": 64,
                "hrv_rmssd_milli": 31.813562,
                "spo2_percentage": 95.6875,
                "skin_temp_celsius": 33.7,
            },
        }
        recovery = Recovery.model_validate(data)

        assert recovery.cycle_id == 93845
        assert recovery.sleep_id == "123e4567-e89b-12d3-a456-426614174000"
        assert recovery.user_id == 10129
        assert recovery.score_state == ScoreState.SCORED
        assert recovery.score is not None
        assert recovery.score.recovery_score == 44

    def test_parse_collection_response(self) -> None:
        """Test parsing a paginated recovery collection response."""
        data = {
            "records": [
                {
                    "cycle_id": 93845,
                    "sleep_id": "123e4567-e89b-12d3-a456-426614174000",
                    "user_id": 10129,
                    "created_at": "2022-04-24T11:25:44.774Z",
                    "updated_at": "2022-04-24T14:25:44.774Z",
                    "score_state": "SCORED",
                    "score": {
                        "user_calibrating": False,
                        "recovery_score": 44,
                        "resting_heart_rate": 64,
                        "hrv_rmssd_milli": 31.813562,
                        "spo2_percentage": 95.6875,
                        "skin_temp_celsius": 33.7,
                    },
                }
            ],
            "next_token": "MTIzOjEyMzEyMw",
        }
        response = PaginatedResponse[Recovery].model_validate(data)

        assert len(response.records) == 1
        assert response.records[0].cycle_id == 93845
        assert response.next_token == "MTIzOjEyMzEyMw"


class TestSleepStageSummary:
    """Tests for SleepStageSummary model."""

    def test_parse_valid_summary(self) -> None:
        """Test parsing a valid sleep stage summary."""
        data = {
            "total_in_bed_time_milli": 30272735,
            "total_awake_time_milli": 1403507,
            "total_no_data_time_milli": 0,
            "total_light_sleep_time_milli": 14905851,
            "total_slow_wave_sleep_time_milli": 6630370,
            "total_rem_sleep_time_milli": 5879573,
            "sleep_cycle_count": 3,
            "disturbance_count": 12,
        }
        summary = SleepStageSummary.model_validate(data)

        assert summary.total_in_bed_time_milli == 30272735
        assert summary.total_awake_time_milli == 1403507
        assert summary.total_no_data_time_milli == 0
        assert summary.total_light_sleep_time_milli == 14905851
        assert summary.total_slow_wave_sleep_time_milli == 6630370
        assert summary.total_rem_sleep_time_milli == 5879573
        assert summary.sleep_cycle_count == 3
        assert summary.disturbance_count == 12


class TestSleepNeeded:
    """Tests for SleepNeeded model."""

    def test_parse_valid_sleep_needed(self) -> None:
        """Test parsing valid sleep needed data."""
        data = {
            "baseline_milli": 27395716,
            "need_from_sleep_debt_milli": 352230,
            "need_from_recent_strain_milli": 208595,
            "need_from_recent_nap_milli": -12312,
        }
        sleep_needed = SleepNeeded.model_validate(data)

        assert sleep_needed.baseline_milli == 27395716
        assert sleep_needed.need_from_sleep_debt_milli == 352230
        assert sleep_needed.need_from_recent_strain_milli == 208595
        assert sleep_needed.need_from_recent_nap_milli == -12312


class TestSleepScore:
    """Tests for SleepScore model."""

    def test_parse_valid_score(self) -> None:
        """Test parsing a valid sleep score."""
        data = {
            "stage_summary": {
                "total_in_bed_time_milli": 30272735,
                "total_awake_time_milli": 1403507,
                "total_no_data_time_milli": 0,
                "total_light_sleep_time_milli": 14905851,
                "total_slow_wave_sleep_time_milli": 6630370,
                "total_rem_sleep_time_milli": 5879573,
                "sleep_cycle_count": 3,
                "disturbance_count": 12,
            },
            "sleep_needed": {
                "baseline_milli": 27395716,
                "need_from_sleep_debt_milli": 352230,
                "need_from_recent_strain_milli": 208595,
                "need_from_recent_nap_milli": -12312,
            },
            "respiratory_rate": 16.11328125,
            "sleep_performance_percentage": 98,
            "sleep_consistency_percentage": 90,
            "sleep_efficiency_percentage": 91.69533848,
        }
        score = SleepScore.model_validate(data)

        assert score.respiratory_rate == 16.11328125
        assert score.sleep_performance_percentage == 98
        assert score.sleep_consistency_percentage == 90
        assert score.sleep_efficiency_percentage == 91.69533848
        assert score.stage_summary.sleep_cycle_count == 3
        assert score.sleep_needed.baseline_milli == 27395716


class TestSleep:
    """Tests for Sleep model."""

    def test_parse_valid_response(self) -> None:
        """Test parsing a valid sleep API response."""
        data = {
            "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
            "cycle_id": 93845,
            "v1_id": 93845,
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "nap": False,
            "score_state": "SCORED",
            "score": {
                "stage_summary": {
                    "total_in_bed_time_milli": 30272735,
                    "total_awake_time_milli": 1403507,
                    "total_no_data_time_milli": 0,
                    "total_light_sleep_time_milli": 14905851,
                    "total_slow_wave_sleep_time_milli": 6630370,
                    "total_rem_sleep_time_milli": 5879573,
                    "sleep_cycle_count": 3,
                    "disturbance_count": 12,
                },
                "sleep_needed": {
                    "baseline_milli": 27395716,
                    "need_from_sleep_debt_milli": 352230,
                    "need_from_recent_strain_milli": 208595,
                    "need_from_recent_nap_milli": -12312,
                },
                "respiratory_rate": 16.11328125,
                "sleep_performance_percentage": 98,
                "sleep_consistency_percentage": 90,
                "sleep_efficiency_percentage": 91.69533848,
            },
        }
        sleep = Sleep.model_validate(data)

        assert sleep.id == "ecfc6a15-4661-442f-a9a4-f160dd7afae8"
        assert sleep.cycle_id == 93845
        assert sleep.v1_id == 93845
        assert sleep.user_id == 10129
        assert sleep.nap is False
        assert sleep.score_state == ScoreState.SCORED
        assert sleep.score is not None
        assert sleep.score.sleep_performance_percentage == 98

    def test_parse_nap(self) -> None:
        """Test parsing a nap entry."""
        data = {
            "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
            "cycle_id": 93845,
            "v1_id": 93846,
            "user_id": 10129,
            "created_at": "2022-04-24T15:00:00.000Z",
            "updated_at": "2022-04-24T16:30:00.000Z",
            "start": "2022-04-24T14:00:00.000Z",
            "end": "2022-04-24T15:30:00.000Z",
            "timezone_offset": "-05:00",
            "nap": True,
            "score_state": "PENDING",
        }
        sleep = Sleep.model_validate(data)

        assert sleep.nap is True
        assert sleep.score_state == ScoreState.PENDING
        assert sleep.score is None

    def test_parse_collection_response(self) -> None:
        """Test parsing a paginated sleep collection response."""
        data = {
            "records": [
                {
                    "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
                    "cycle_id": 93845,
                    "v1_id": 93845,
                    "user_id": 10129,
                    "created_at": "2022-04-24T11:25:44.774Z",
                    "updated_at": "2022-04-24T14:25:44.774Z",
                    "start": "2022-04-24T02:25:44.774Z",
                    "end": "2022-04-24T10:25:44.774Z",
                    "timezone_offset": "-05:00",
                    "nap": False,
                    "score_state": "SCORED",
                    "score": {
                        "stage_summary": {
                            "total_in_bed_time_milli": 30272735,
                            "total_awake_time_milli": 1403507,
                            "total_no_data_time_milli": 0,
                            "total_light_sleep_time_milli": 14905851,
                            "total_slow_wave_sleep_time_milli": 6630370,
                            "total_rem_sleep_time_milli": 5879573,
                            "sleep_cycle_count": 3,
                            "disturbance_count": 12,
                        },
                        "sleep_needed": {
                            "baseline_milli": 27395716,
                            "need_from_sleep_debt_milli": 352230,
                            "need_from_recent_strain_milli": 208595,
                            "need_from_recent_nap_milli": -12312,
                        },
                        "respiratory_rate": 16.11328125,
                        "sleep_performance_percentage": 98,
                        "sleep_consistency_percentage": 90,
                        "sleep_efficiency_percentage": 91.69533848,
                    },
                }
            ],
            "next_token": "MTIzOjEyMzEyMw",
        }
        response = PaginatedResponse[Sleep].model_validate(data)

        assert len(response.records) == 1
        assert response.records[0].id == "ecfc6a15-4661-442f-a9a4-f160dd7afae8"
        assert response.next_token == "MTIzOjEyMzEyMw"


class TestZoneDurations:
    """Tests for ZoneDurations model."""

    def test_parse_valid_durations(self) -> None:
        """Test parsing valid zone durations."""
        data = {
            "zone_zero_milli": 300000,
            "zone_one_milli": 600000,
            "zone_two_milli": 900000,
            "zone_three_milli": 900000,
            "zone_four_milli": 600000,
            "zone_five_milli": 300000,
        }
        zones = ZoneDurations.model_validate(data)

        assert zones.zone_zero_milli == 300000
        assert zones.zone_one_milli == 600000
        assert zones.zone_two_milli == 900000
        assert zones.zone_three_milli == 900000
        assert zones.zone_four_milli == 600000
        assert zones.zone_five_milli == 300000


class TestWorkoutScore:
    """Tests for WorkoutScore model."""

    def test_parse_valid_score(self) -> None:
        """Test parsing a valid workout score."""
        data = {
            "strain": 8.2463,
            "average_heart_rate": 123,
            "max_heart_rate": 146,
            "kilojoule": 1569.34033203125,
            "percent_recorded": 100,
            "distance_meter": 1772.77035916,
            "altitude_gain_meter": 46.64384460449,
            "altitude_change_meter": -0.781372010707855,
            "zone_durations": {
                "zone_zero_milli": 300000,
                "zone_one_milli": 600000,
                "zone_two_milli": 900000,
                "zone_three_milli": 900000,
                "zone_four_milli": 600000,
                "zone_five_milli": 300000,
            },
        }
        score = WorkoutScore.model_validate(data)

        assert score.strain == 8.2463
        assert score.average_heart_rate == 123
        assert score.max_heart_rate == 146
        assert score.kilojoule == 1569.34033203125
        assert score.percent_recorded == 100
        assert score.distance_meter == 1772.77035916
        assert score.altitude_gain_meter == 46.64384460449
        assert score.altitude_change_meter == -0.781372010707855
        assert score.zone_durations.zone_five_milli == 300000

    def test_parse_score_without_optional_fields(self) -> None:
        """Test parsing workout score without optional distance/altitude fields."""
        data = {
            "strain": 5.0,
            "average_heart_rate": 100,
            "max_heart_rate": 130,
            "kilojoule": 800.0,
            "percent_recorded": 95.5,
            "zone_durations": {
                "zone_zero_milli": 100000,
                "zone_one_milli": 200000,
                "zone_two_milli": 300000,
                "zone_three_milli": 200000,
                "zone_four_milli": 100000,
                "zone_five_milli": 50000,
            },
        }
        score = WorkoutScore.model_validate(data)

        assert score.distance_meter is None
        assert score.altitude_gain_meter is None
        assert score.altitude_change_meter is None


class TestWorkout:
    """Tests for Workout model."""

    def test_parse_valid_response(self) -> None:
        """Test parsing a valid workout API response."""
        data = {
            "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
            "v1_id": 1043,
            "user_id": 9012,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "sport_name": "running",
            "score_state": "SCORED",
            "score": {
                "strain": 8.2463,
                "average_heart_rate": 123,
                "max_heart_rate": 146,
                "kilojoule": 1569.34033203125,
                "percent_recorded": 100,
                "distance_meter": 1772.77035916,
                "altitude_gain_meter": 46.64384460449,
                "altitude_change_meter": -0.781372010707855,
                "zone_durations": {
                    "zone_zero_milli": 300000,
                    "zone_one_milli": 600000,
                    "zone_two_milli": 900000,
                    "zone_three_milli": 900000,
                    "zone_four_milli": 600000,
                    "zone_five_milli": 300000,
                },
            },
            "sport_id": 1,
        }
        workout = Workout.model_validate(data)

        assert workout.id == "ecfc6a15-4661-442f-a9a4-f160dd7afae8"
        assert workout.v1_id == 1043
        assert workout.user_id == 9012
        assert workout.sport_id == 1
        assert workout.sport_name == "running"
        assert workout.score_state == ScoreState.SCORED
        assert workout.score is not None
        assert workout.score.strain == 8.2463

    def test_parse_workout_pending(self) -> None:
        """Test parsing a workout with pending score."""
        data = {
            "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
            "v1_id": 1043,
            "user_id": 9012,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "sport_name": "cycling",
            "score_state": "PENDING",
            "sport_id": 2,
        }
        workout = Workout.model_validate(data)

        assert workout.score_state == ScoreState.PENDING
        assert workout.score is None

    def test_parse_collection_response(self) -> None:
        """Test parsing a paginated workout collection response."""
        data = {
            "records": [
                {
                    "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
                    "v1_id": 1043,
                    "user_id": 9012,
                    "created_at": "2022-04-24T11:25:44.774Z",
                    "updated_at": "2022-04-24T14:25:44.774Z",
                    "start": "2022-04-24T02:25:44.774Z",
                    "end": "2022-04-24T10:25:44.774Z",
                    "timezone_offset": "-05:00",
                    "sport_name": "running",
                    "score_state": "SCORED",
                    "score": {
                        "strain": 8.2463,
                        "average_heart_rate": 123,
                        "max_heart_rate": 146,
                        "kilojoule": 1569.34033203125,
                        "percent_recorded": 100,
                        "distance_meter": 1772.77035916,
                        "altitude_gain_meter": 46.64384460449,
                        "altitude_change_meter": -0.781372010707855,
                        "zone_durations": {
                            "zone_zero_milli": 300000,
                            "zone_one_milli": 600000,
                            "zone_two_milli": 900000,
                            "zone_three_milli": 900000,
                            "zone_four_milli": 600000,
                            "zone_five_milli": 300000,
                        },
                    },
                    "sport_id": 1,
                }
            ],
            "next_token": "MTIzOjEyMzEyMw",
        }
        response = PaginatedResponse[Workout].model_validate(data)

        assert len(response.records) == 1
        assert response.records[0].id == "ecfc6a15-4661-442f-a9a4-f160dd7afae8"
        assert response.next_token == "MTIzOjEyMzEyMw"


class TestPaginatedResponse:
    """Tests for PaginatedResponse model."""

    def test_empty_records(self) -> None:
        """Test parsing response with empty records."""
        data = {
            "records": [],
            "next_token": None,
        }
        response = PaginatedResponse[Cycle].model_validate(data)

        assert len(response.records) == 0
        assert response.next_token is None

    def test_no_next_token(self) -> None:
        """Test parsing response without next_token (last page)."""
        data = {
            "records": [
                {
                    "id": 93845,
                    "user_id": 10129,
                    "created_at": "2022-04-24T11:25:44.774Z",
                    "updated_at": "2022-04-24T14:25:44.774Z",
                    "start": "2022-04-24T02:25:44.774Z",
                    "end": "2022-04-24T10:25:44.774Z",
                    "timezone_offset": "-05:00",
                    "score_state": "SCORED",
                    "score": {
                        "strain": 5.2951527,
                        "kilojoule": 8288.297,
                        "average_heart_rate": 68,
                        "max_heart_rate": 141,
                    },
                }
            ],
        }
        response = PaginatedResponse[Cycle].model_validate(data)

        assert len(response.records) == 1
        assert response.next_token is None


class TestModelSerialization:
    """Tests for model serialization (model_dump)."""

    def test_cycle_roundtrip(self) -> None:
        """Test that Cycle can be serialized and deserialized."""
        data = {
            "id": 93845,
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "score_state": "SCORED",
            "score": {
                "strain": 5.2951527,
                "kilojoule": 8288.297,
                "average_heart_rate": 68,
                "max_heart_rate": 141,
            },
        }
        cycle = Cycle.model_validate(data)
        dumped = cycle.model_dump(mode="json")

        # Re-parse the dumped data
        cycle2 = Cycle.model_validate(dumped)

        assert cycle2.id == cycle.id
        assert cycle2.score_state == cycle.score_state
        assert cycle2.score is not None
        assert cycle2.score.strain == cycle.score.strain

    def test_sleep_roundtrip(self) -> None:
        """Test that Sleep can be serialized and deserialized."""
        data = {
            "id": "ecfc6a15-4661-442f-a9a4-f160dd7afae8",
            "cycle_id": 93845,
            "v1_id": 93845,
            "user_id": 10129,
            "created_at": "2022-04-24T11:25:44.774Z",
            "updated_at": "2022-04-24T14:25:44.774Z",
            "start": "2022-04-24T02:25:44.774Z",
            "end": "2022-04-24T10:25:44.774Z",
            "timezone_offset": "-05:00",
            "nap": False,
            "score_state": "SCORED",
            "score": {
                "stage_summary": {
                    "total_in_bed_time_milli": 30272735,
                    "total_awake_time_milli": 1403507,
                    "total_no_data_time_milli": 0,
                    "total_light_sleep_time_milli": 14905851,
                    "total_slow_wave_sleep_time_milli": 6630370,
                    "total_rem_sleep_time_milli": 5879573,
                    "sleep_cycle_count": 3,
                    "disturbance_count": 12,
                },
                "sleep_needed": {
                    "baseline_milli": 27395716,
                    "need_from_sleep_debt_milli": 352230,
                    "need_from_recent_strain_milli": 208595,
                    "need_from_recent_nap_milli": -12312,
                },
                "respiratory_rate": 16.11328125,
                "sleep_performance_percentage": 98,
                "sleep_consistency_percentage": 90,
                "sleep_efficiency_percentage": 91.69533848,
            },
        }
        sleep = Sleep.model_validate(data)
        dumped = sleep.model_dump(mode="json")

        # Re-parse the dumped data
        sleep2 = Sleep.model_validate(dumped)

        assert sleep2.id == sleep.id
        assert sleep2.score is not None
        assert sleep2.score.sleep_performance_percentage == sleep.score.sleep_performance_percentage
