"""Tests for whoop_sync.core.client module."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest

from whoop_sync.core.auth import OAuthToken
from whoop_sync.core.client import (
    APIError,
    ClientError,
    NotAuthenticatedError,
    WhoopSyncClient,
    _convert_cycle_score,
    _convert_recovery_score,
    _convert_score_state,
    _convert_sleep_score,
    _convert_workout_score,
)
from whoop_sync.core.config import Config
from whoop_sync.core.models import (
    BodyMeasurement,
    Cycle,
    CycleScore,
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


# =============================================================================
# Test Fixtures
# =============================================================================


@pytest.fixture
def config(tmp_path: Path) -> Config:
    """Create a test config."""
    return Config(
        profile_path=tmp_path,
        client_id="test_client_id",
        client_secret="test_client_secret",
        redirect_uri="http://localhost:8338/callback",
    )


@pytest.fixture
def valid_token(tmp_path: Path) -> OAuthToken:
    """Create a valid OAuth token and save it."""
    token = OAuthToken(
        access_token="test_access_token",
        refresh_token="test_refresh_token",
        expires_in=3600,
        created_at=datetime.now(timezone.utc),
    )
    return token


@pytest.fixture
def mock_whoopy_client() -> MagicMock:
    """Create a mock WhoopClient."""
    mock = MagicMock()
    
    # Mock user handler
    mock.user.get_profile.return_value = MagicMock(
        user_id=12345,
        email="test@example.com",
        first_name="Test",
        last_name="User",
    )
    mock.user.get_body_measurements.return_value = MagicMock(
        height_meter=1.75,
        weight_kilogram=70.0,
        max_heart_rate=190,
    )
    
    return mock


# =============================================================================
# Score State Conversion Tests
# =============================================================================


class TestScoreStateConversion:
    """Tests for score state conversion."""

    def test_convert_scored_state(self) -> None:
        """Test converting SCORED state."""
        assert _convert_score_state("SCORED") == ScoreState.SCORED

    def test_convert_pending_score_state(self) -> None:
        """Test converting PENDING_SCORE state (whoopy format)."""
        assert _convert_score_state("PENDING_SCORE") == ScoreState.PENDING

    def test_convert_pending_state(self) -> None:
        """Test converting PENDING state."""
        assert _convert_score_state("PENDING") == ScoreState.PENDING

    def test_convert_unscorable_state(self) -> None:
        """Test converting UNSCORABLE state."""
        assert _convert_score_state("UNSCORABLE") == ScoreState.UNSCORABLE

    def test_convert_unknown_state(self) -> None:
        """Test converting unknown state defaults to PENDING."""
        assert _convert_score_state("UNKNOWN") == ScoreState.PENDING


# =============================================================================
# Score Conversion Tests
# =============================================================================


class TestCycleScoreConversion:
    """Tests for cycle score conversion."""

    def test_convert_none_score(self) -> None:
        """Test converting None score returns None."""
        assert _convert_cycle_score(None) is None

    def test_convert_cycle_score(self) -> None:
        """Test converting cycle score."""
        mock_score = MagicMock(
            strain=15.5,
            kilojoule=2500.0,
            average_heart_rate=75,
            max_heart_rate=165,
        )
        
        result = _convert_cycle_score(mock_score)
        
        assert result is not None
        assert result.strain == 15.5
        assert result.kilojoule == 2500.0
        assert result.average_heart_rate == 75
        assert result.max_heart_rate == 165


class TestRecoveryScoreConversion:
    """Tests for recovery score conversion."""

    def test_convert_none_score(self) -> None:
        """Test converting None score returns None."""
        assert _convert_recovery_score(None) is None

    def test_convert_recovery_score(self) -> None:
        """Test converting recovery score."""
        mock_score = MagicMock(
            user_calibrating=False,
            recovery_score=85.5,
            resting_heart_rate=52.3,
            hrv_rmssd_milli=65.7,
            spo2_percentage=98.5,
            skin_temp_celsius=36.2,
        )
        
        result = _convert_recovery_score(mock_score)
        
        assert result is not None
        assert result.user_calibrating is False
        assert result.recovery_score == 85
        assert result.resting_heart_rate == 52
        assert result.hrv_rmssd_milli == 65.7
        assert result.spo2_percentage == 98.5
        assert result.skin_temp_celsius == 36.2


class TestSleepScoreConversion:
    """Tests for sleep score conversion."""

    def test_convert_none_score(self) -> None:
        """Test converting None score returns None."""
        assert _convert_sleep_score(None) is None

    def test_convert_sleep_score(self) -> None:
        """Test converting sleep score with all fields."""
        mock_stage_summary = MagicMock(
            total_in_bed_time_milli=28800000,
            total_awake_time_milli=1800000,
            total_no_data_time_milli=0,
            total_light_sleep_time_milli=14400000,
            total_slow_wave_sleep_time_milli=5400000,
            total_rem_sleep_time_milli=7200000,
            sleep_cycle_count=5,
            disturbance_count=2,
        )
        
        mock_sleep_needed = MagicMock(
            baseline_milli=28800000,
            need_from_sleep_debt_milli=1800000,
            need_from_recent_strain_milli=900000,
            need_from_recent_nap_milli=-1800000,
        )
        
        mock_score = MagicMock(
            stage_summary=mock_stage_summary,
            sleep_needed=mock_sleep_needed,
            respiratory_rate=14.5,
            sleep_performance_percentage=95.0,
            sleep_consistency_percentage=88.0,
            sleep_efficiency_percentage=92.0,
        )
        
        result = _convert_sleep_score(mock_score)
        
        assert result is not None
        assert result.stage_summary.total_in_bed_time_milli == 28800000
        assert result.stage_summary.sleep_cycle_count == 5
        assert result.sleep_needed.baseline_milli == 28800000
        assert result.respiratory_rate == 14.5
        assert result.sleep_performance_percentage == 95.0


class TestWorkoutScoreConversion:
    """Tests for workout score conversion."""

    def test_convert_none_score(self) -> None:
        """Test converting None score returns None."""
        assert _convert_workout_score(None) is None

    def test_convert_workout_score(self) -> None:
        """Test converting workout score."""
        mock_zone_durations = MagicMock(
            zone_zero_milli=300000,
            zone_one_milli=600000,
            zone_two_milli=900000,
            zone_three_milli=1200000,
            zone_four_milli=600000,
            zone_five_milli=300000,
        )
        
        mock_score = MagicMock(
            strain=12.5,
            average_heart_rate=145,
            max_heart_rate=175,
            kilojoule=1500.0,
            percent_recorded=98.5,
            distance_meter=5000.0,
            altitude_gain_meter=100.0,
            altitude_change_meter=50.0,
            zone_durations=mock_zone_durations,
        )
        
        result = _convert_workout_score(mock_score)
        
        assert result is not None
        assert result.strain == 12.5
        assert result.average_heart_rate == 145
        assert result.distance_meter == 5000.0
        assert result.zone_durations.zone_three_milli == 1200000


# =============================================================================
# Client Initialization Tests
# =============================================================================


class TestWhoopSyncClientInit:
    """Tests for WhoopSyncClient initialization."""

    def test_init_with_config(self, config: Config) -> None:
        """Test initialization with config."""
        client = WhoopSyncClient(config=config)
        
        assert client.config == config
        assert client.auth_manager is not None

    def test_init_with_profile_path(self, tmp_path: Path) -> None:
        """Test initialization with profile_path."""
        # Create config file
        config_file = tmp_path / "config.json"
        config_file.write_text(
            '{"client_id": "test_id", "client_secret": "test_secret"}'
        )
        
        client = WhoopSyncClient(profile_path=tmp_path)
        
        assert client.config.profile_path == tmp_path

    def test_init_without_credentials_raises_error(self, tmp_path: Path) -> None:
        """Test initialization without credentials raises ValueError."""
        config = Config(profile_path=tmp_path)
        
        with pytest.raises(ValueError, match="OAuth credentials required"):
            WhoopSyncClient(config=config)

    def test_close_without_client(self, config: Config) -> None:
        """Test close() when client is not initialized."""
        client = WhoopSyncClient(config=config)
        # Should not raise
        client.close()


# =============================================================================
# Client Authentication Tests
# =============================================================================


class TestWhoopSyncClientAuth:
    """Tests for WhoopSyncClient authentication."""

    @pytest.mark.asyncio
    async def test_ensure_client_no_token_raises_error(self, config: Config) -> None:
        """Test _ensure_client raises NotAuthenticatedError when no token."""
        client = WhoopSyncClient(config=config)
        
        with pytest.raises(NotAuthenticatedError, match="No authentication token"):
            await client._ensure_client()

    @pytest.mark.asyncio
    async def test_ensure_client_with_valid_token(
        self, config: Config, valid_token: OAuthToken
    ) -> None:
        """Test _ensure_client initializes client with valid token."""
        # Save token to config path
        valid_token.save(config.token_file)
        
        client = WhoopSyncClient(config=config)
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = MagicMock()
            
            result = await client._ensure_client()
            
            mock_whoopy.from_token.assert_called_once()
            assert result is not None

    def test_is_authenticated_true_when_token_exists(
        self, config: Config, valid_token: OAuthToken
    ) -> None:
        """Test is_authenticated returns True when token exists."""
        valid_token.save(config.token_file)
        
        client = WhoopSyncClient(config=config)
        
        assert client.is_authenticated is True

    def test_is_authenticated_false_when_no_token(self, config: Config) -> None:
        """Test is_authenticated returns False when no token."""
        client = WhoopSyncClient(config=config)
        
        assert client.is_authenticated is False


# =============================================================================
# Client Context Manager Tests
# =============================================================================


class TestWhoopSyncClientContextManager:
    """Tests for WhoopSyncClient context manager."""

    @pytest.mark.asyncio
    async def test_context_manager_closes_client(
        self, config: Config, valid_token: OAuthToken
    ) -> None:
        """Test context manager closes client on exit."""
        valid_token.save(config.token_file)
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_client = MagicMock()
            mock_whoopy.from_token.return_value = mock_client
            
            async with WhoopSyncClient(config=config) as client:
                assert client._client is not None
            
            mock_client.close.assert_called_once()


# =============================================================================
# Client API Method Tests
# =============================================================================


class TestWhoopSyncClientAPIMethods:
    """Tests for WhoopSyncClient API methods."""

    @pytest.fixture
    def authenticated_client(
        self, config: Config, valid_token: OAuthToken
    ) -> WhoopSyncClient:
        """Create an authenticated client."""
        valid_token.save(config.token_file)
        return WhoopSyncClient(config=config)

    @pytest.mark.asyncio
    async def test_get_profile(self, authenticated_client: WhoopSyncClient) -> None:
        """Test get_profile returns UserProfile."""
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.user.get_profile.return_value = MagicMock(
            user_id=12345,
            email="test@example.com",
            first_name="Test",
            last_name="User",
        )
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            profile = await authenticated_client.get_profile()
            
            assert isinstance(profile, UserProfile)
            assert profile.user_id == 12345
            assert profile.email == "test@example.com"
            assert profile.first_name == "Test"
            assert profile.last_name == "User"

    @pytest.mark.asyncio
    async def test_get_body_measurement(
        self, authenticated_client: WhoopSyncClient
    ) -> None:
        """Test get_body_measurement returns BodyMeasurement."""
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.user.get_body_measurements.return_value = MagicMock(
            height_meter=1.75,
            weight_kilogram=70.0,
            max_heart_rate=190,
        )
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            measurement = await authenticated_client.get_body_measurement()
            
            assert isinstance(measurement, BodyMeasurement)
            assert measurement.height_meter == 1.75
            assert measurement.weight_kilogram == 70.0
            assert measurement.max_heart_rate == 190

    @pytest.mark.asyncio
    async def test_get_cycles(self, authenticated_client: WhoopSyncClient) -> None:
        """Test get_cycles returns list of Cycle."""
        mock_cycle = MagicMock(
            id=1001,
            user_id=12345,
            created_at=datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
            start=datetime(2024, 1, 1, 6, 0, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 2, 6, 0, 0, tzinfo=timezone.utc),
            timezone_offset="-05:00",
            score_state=MagicMock(value="SCORED"),
            score=MagicMock(
                strain=14.5,
                kilojoule=2000.0,
                average_heart_rate=72,
                max_heart_rate=160,
            ),
        )
        
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.cycles.get_all.return_value = [mock_cycle]
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            cycles = await authenticated_client.get_cycles(
                start="2024-01-01",
                end="2024-01-31",
            )
            
            assert len(cycles) == 1
            assert isinstance(cycles[0], Cycle)
            assert cycles[0].id == 1001
            assert cycles[0].score_state == ScoreState.SCORED
            assert cycles[0].score is not None
            assert cycles[0].score.strain == 14.5

    @pytest.mark.asyncio
    async def test_get_recoveries(
        self, authenticated_client: WhoopSyncClient
    ) -> None:
        """Test get_recoveries returns list of Recovery."""
        mock_recovery = MagicMock(
            cycle_id=1001,
            sleep_id=UUID("12345678-1234-5678-1234-567812345678"),
            user_id=12345,
            created_at=datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2024, 1, 1, 6, 0, 0, tzinfo=timezone.utc),
            score_state=MagicMock(value="SCORED"),
            score=MagicMock(
                user_calibrating=False,
                recovery_score=85.0,
                resting_heart_rate=52.0,
                hrv_rmssd_milli=65.5,
                spo2_percentage=98.5,
                skin_temp_celsius=None,
            ),
        )
        
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.recovery.get_all.return_value = [mock_recovery]
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            recoveries = await authenticated_client.get_recoveries()
            
            assert len(recoveries) == 1
            assert isinstance(recoveries[0], Recovery)
            assert recoveries[0].cycle_id == 1001
            assert recoveries[0].sleep_id == "12345678-1234-5678-1234-567812345678"
            assert recoveries[0].score is not None
            assert recoveries[0].score.recovery_score == 85

    @pytest.mark.asyncio
    async def test_get_sleeps(self, authenticated_client: WhoopSyncClient) -> None:
        """Test get_sleeps returns list of Sleep."""
        mock_stage_summary = MagicMock(
            total_in_bed_time_milli=28800000,
            total_awake_time_milli=1800000,
            total_no_data_time_milli=0,
            total_light_sleep_time_milli=14400000,
            total_slow_wave_sleep_time_milli=5400000,
            total_rem_sleep_time_milli=7200000,
            sleep_cycle_count=5,
            disturbance_count=2,
        )
        
        mock_sleep_needed = MagicMock(
            baseline_milli=28800000,
            need_from_sleep_debt_milli=1800000,
            need_from_recent_strain_milli=900000,
            need_from_recent_nap_milli=0,
        )
        
        mock_sleep = MagicMock(
            id=UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
            v1_id=99999,
            user_id=12345,
            created_at=datetime(2024, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2024, 1, 1, 8, 0, 0, tzinfo=timezone.utc),
            start=datetime(2024, 1, 1, 22, 0, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 2, 6, 0, 0, tzinfo=timezone.utc),
            timezone_offset="-05:00",
            nap=False,
            score_state=MagicMock(value="SCORED"),
            score=MagicMock(
                stage_summary=mock_stage_summary,
                sleep_needed=mock_sleep_needed,
                respiratory_rate=14.5,
                sleep_performance_percentage=95.0,
                sleep_consistency_percentage=88.0,
                sleep_efficiency_percentage=92.0,
            ),
        )
        
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.sleep.get_all.return_value = [mock_sleep]
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            sleeps = await authenticated_client.get_sleeps()
            
            assert len(sleeps) == 1
            assert isinstance(sleeps[0], Sleep)
            assert sleeps[0].id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
            assert sleeps[0].nap is False
            assert sleeps[0].score is not None
            assert sleeps[0].score.respiratory_rate == 14.5

    @pytest.mark.asyncio
    async def test_get_workouts(self, authenticated_client: WhoopSyncClient) -> None:
        """Test get_workouts returns list of Workout."""
        mock_zone_durations = MagicMock(
            zone_zero_milli=60000,
            zone_one_milli=300000,
            zone_two_milli=600000,
            zone_three_milli=900000,
            zone_four_milli=600000,
            zone_five_milli=300000,
        )
        
        mock_workout = MagicMock(
            id=UUID("11111111-2222-3333-4444-555555555555"),
            v1_id=88888,
            user_id=12345,
            created_at=datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc),
            updated_at=datetime(2024, 1, 1, 11, 0, 0, tzinfo=timezone.utc),
            start=datetime(2024, 1, 1, 10, 0, 0, tzinfo=timezone.utc),
            end=datetime(2024, 1, 1, 11, 0, 0, tzinfo=timezone.utc),
            timezone_offset="-05:00",
            sport_id=1,
            sport_name="Running",
            score_state=MagicMock(value="SCORED"),
            score=MagicMock(
                strain=12.5,
                average_heart_rate=145,
                max_heart_rate=175,
                kilojoule=1200.0,
                percent_recorded=98.5,
                distance_meter=5000.0,
                altitude_gain_meter=50.0,
                altitude_change_meter=10.0,
                zone_durations=mock_zone_durations,
            ),
        )
        
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.workouts.get_all.return_value = [mock_workout]
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            workouts = await authenticated_client.get_workouts()
            
            assert len(workouts) == 1
            assert isinstance(workouts[0], Workout)
            assert workouts[0].id == "11111111-2222-3333-4444-555555555555"
            assert workouts[0].sport_name == "Running"
            assert workouts[0].score is not None
            assert workouts[0].score.distance_meter == 5000.0


# =============================================================================
# Token Refresh Tests
# =============================================================================


class TestWhoopSyncClientTokenRefresh:
    """Tests for WhoopSyncClient token refresh handling."""

    @pytest.mark.asyncio
    async def test_token_refresh_on_401(
        self, config: Config, valid_token: OAuthToken
    ) -> None:
        """Test automatic token refresh on TokenExpiredError."""
        from whoopy.exceptions import TokenExpiredError
        
        valid_token.save(config.token_file)
        client = WhoopSyncClient(config=config)
        
        # First call raises TokenExpiredError, second succeeds
        mock_whoopy_client = MagicMock()
        mock_whoopy_client.user.get_profile.side_effect = [
            TokenExpiredError("Token expired"),
            MagicMock(
                user_id=12345,
                email="test@example.com",
                first_name="Test",
                last_name="User",
            ),
        ]
        mock_whoopy_client.close = MagicMock()
        
        refreshed_token = OAuthToken(
            access_token="refreshed_access_token",
            refresh_token="refreshed_refresh_token",
            expires_in=3600,
            created_at=datetime.now(timezone.utc),
        )
        
        with patch("whoop_sync.core.client.WhoopClient") as mock_whoopy:
            mock_whoopy.from_token.return_value = mock_whoopy_client
            
            with patch.object(
                client.auth_manager, "refresh_token", new_callable=AsyncMock
            ) as mock_refresh:
                mock_refresh.return_value = refreshed_token
                
                profile = await client.get_profile()
                
                assert profile.user_id == 12345
                mock_refresh.assert_called_once()

    @pytest.mark.asyncio
    async def test_handle_token_refresh_no_token_raises_error(
        self, config: Config
    ) -> None:
        """Test _handle_token_refresh raises NotAuthenticatedError when no token."""
        client = WhoopSyncClient(config=config)
        
        with pytest.raises(NotAuthenticatedError, match="No token to refresh"):
            await client._handle_token_refresh()


# =============================================================================
# Token Info Tests
# =============================================================================


class TestWhoopSyncClientTokenInfo:
    """Tests for WhoopSyncClient token info."""

    @pytest.mark.asyncio
    async def test_get_token_info_with_token(
        self, config: Config, valid_token: OAuthToken
    ) -> None:
        """Test get_token_info returns token information."""
        valid_token.save(config.token_file)
        client = WhoopSyncClient(config=config)
        
        info = await client.get_token_info()
        
        assert info["is_expired"] is False
        assert info["expires_at"] is not None
        assert "offline" in str(info["scopes"])

    @pytest.mark.asyncio
    async def test_get_token_info_without_token(self, config: Config) -> None:
        """Test get_token_info returns None values when no token."""
        client = WhoopSyncClient(config=config)
        
        info = await client.get_token_info()
        
        assert info["is_expired"] is True
        assert info["expires_at"] is None
        assert info["scopes"] is None
