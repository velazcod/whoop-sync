"""High-level wrapper around the whoopy library.

This module provides WhoopSyncClient, a typed wrapper around whoopy.WhoopClient
that integrates with our authentication system and returns our Pydantic models.

Example:
    from whoop_sync.core import get_config
    from whoop_sync.core.client import WhoopSyncClient

    config = get_config()
    async with WhoopSyncClient(config) as client:
        profile = await client.get_profile()
        cycles = await client.get_cycles(start="2024-01-01", end="2024-01-31")
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from whoopy import WhoopClient
from whoopy.exceptions import ResourceNotFoundError, TokenExpiredError

from whoop_sync.core.auth import AuthManager, OAuthToken, TokenRefreshError
from whoop_sync.core.config import Config, get_config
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

if TYPE_CHECKING:
    from types import TracebackType

logger = logging.getLogger(__name__)


# =============================================================================
# Exceptions
# =============================================================================


class ClientError(Exception):
    """Base exception for client errors."""

    pass


class NotAuthenticatedError(ClientError):
    """Raised when no valid token is available."""

    pass


class APIError(ClientError):
    """Raised when API request fails."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


# =============================================================================
# Model Conversion Helpers
# =============================================================================


def _convert_score_state(state: object) -> ScoreState:
    """Convert whoopy score state to our ScoreState enum.
    
    Handles both string values and enum objects from whoopy.
    """
    # Handle enum objects (extract .value if present)
    state_str: str = state.value if hasattr(state, "value") else str(state)  # type: ignore[union-attr]

    # whoopy uses PENDING_SCORE, we use PENDING
    state_map = {
        "SCORED": ScoreState.SCORED,
        "PENDING_SCORE": ScoreState.PENDING,
        "PENDING": ScoreState.PENDING,
        "UNSCORABLE": ScoreState.UNSCORABLE,
    }
    return state_map.get(state_str, ScoreState.PENDING)


def _convert_cycle_score(score: object | None) -> CycleScore | None:
    """Convert whoopy CycleScore to our CycleScore model."""
    if score is None:
        return None
    return CycleScore(
        strain=score.strain,  # type: ignore[attr-defined]
        kilojoule=score.kilojoule,  # type: ignore[attr-defined]
        average_heart_rate=score.average_heart_rate,  # type: ignore[attr-defined]
        max_heart_rate=score.max_heart_rate,  # type: ignore[attr-defined]
    )


def _convert_recovery_score(score: object | None) -> RecoveryScore | None:
    """Convert whoopy RecoveryScore to our RecoveryScore model."""
    if score is None:
        return None
    return RecoveryScore(
        user_calibrating=score.user_calibrating,  # type: ignore[attr-defined]
        recovery_score=int(score.recovery_score),  # type: ignore[attr-defined]
        resting_heart_rate=int(score.resting_heart_rate),  # type: ignore[attr-defined]
        hrv_rmssd_milli=score.hrv_rmssd_milli,  # type: ignore[attr-defined]
        spo2_percentage=score.spo2_percentage,  # type: ignore[attr-defined]
        skin_temp_celsius=score.skin_temp_celsius,  # type: ignore[attr-defined]
    )


def _convert_sleep_stage_summary(summary: object) -> SleepStageSummary:
    """Convert whoopy SleepStageSummary to our SleepStageSummary model."""
    return SleepStageSummary(
        total_in_bed_time_milli=summary.total_in_bed_time_milli,  # type: ignore[attr-defined]
        total_awake_time_milli=summary.total_awake_time_milli,  # type: ignore[attr-defined]
        total_no_data_time_milli=summary.total_no_data_time_milli,  # type: ignore[attr-defined]
        total_light_sleep_time_milli=summary.total_light_sleep_time_milli,  # type: ignore[attr-defined]
        total_slow_wave_sleep_time_milli=summary.total_slow_wave_sleep_time_milli,  # type: ignore[attr-defined]
        total_rem_sleep_time_milli=summary.total_rem_sleep_time_milli,  # type: ignore[attr-defined]
        sleep_cycle_count=summary.sleep_cycle_count,  # type: ignore[attr-defined]
        disturbance_count=summary.disturbance_count,  # type: ignore[attr-defined]
    )


def _convert_sleep_needed(needed: object) -> SleepNeeded:
    """Convert whoopy SleepNeeded to our SleepNeeded model."""
    return SleepNeeded(
        baseline_milli=needed.baseline_milli,  # type: ignore[attr-defined]
        need_from_sleep_debt_milli=needed.need_from_sleep_debt_milli,  # type: ignore[attr-defined]
        need_from_recent_strain_milli=needed.need_from_recent_strain_milli,  # type: ignore[attr-defined]
        need_from_recent_nap_milli=needed.need_from_recent_nap_milli,  # type: ignore[attr-defined]
    )


def _convert_sleep_score(score: object | None) -> SleepScore | None:
    """Convert whoopy SleepScore to our SleepScore model."""
    if score is None:
        return None
    return SleepScore(
        stage_summary=_convert_sleep_stage_summary(score.stage_summary),  # type: ignore[attr-defined]
        sleep_needed=_convert_sleep_needed(score.sleep_needed),  # type: ignore[attr-defined]
        respiratory_rate=score.respiratory_rate or 0.0,  # type: ignore[attr-defined]
        sleep_performance_percentage=score.sleep_performance_percentage or 0.0,  # type: ignore[attr-defined]
        sleep_consistency_percentage=score.sleep_consistency_percentage or 0.0,  # type: ignore[attr-defined]
        sleep_efficiency_percentage=score.sleep_efficiency_percentage or 0.0,  # type: ignore[attr-defined]
    )


def _convert_zone_durations(zones: object) -> ZoneDurations:
    """Convert whoopy ZoneDurations to our ZoneDurations model."""
    return ZoneDurations(
        zone_zero_milli=zones.zone_zero_milli,  # type: ignore[attr-defined]
        zone_one_milli=zones.zone_one_milli,  # type: ignore[attr-defined]
        zone_two_milli=zones.zone_two_milli,  # type: ignore[attr-defined]
        zone_three_milli=zones.zone_three_milli,  # type: ignore[attr-defined]
        zone_four_milli=zones.zone_four_milli,  # type: ignore[attr-defined]
        zone_five_milli=zones.zone_five_milli,  # type: ignore[attr-defined]
    )


def _convert_workout_score(score: object | None) -> WorkoutScore | None:
    """Convert whoopy WorkoutScore to our WorkoutScore model."""
    if score is None:
        return None
    return WorkoutScore(
        strain=score.strain,  # type: ignore[attr-defined]
        average_heart_rate=score.average_heart_rate,  # type: ignore[attr-defined]
        max_heart_rate=score.max_heart_rate,  # type: ignore[attr-defined]
        kilojoule=score.kilojoule,  # type: ignore[attr-defined]
        percent_recorded=score.percent_recorded,  # type: ignore[attr-defined]
        distance_meter=score.distance_meter,  # type: ignore[attr-defined]
        altitude_gain_meter=score.altitude_gain_meter,  # type: ignore[attr-defined]
        altitude_change_meter=score.altitude_change_meter,  # type: ignore[attr-defined]
        zone_durations=_convert_zone_durations(score.zone_durations),  # type: ignore[attr-defined]
    )


# =============================================================================
# Client
# =============================================================================


class WhoopSyncClient:
    """High-level wrapper around whoopy.WhoopClient.

    This client integrates with the AuthManager for authentication and
    returns typed Pydantic models for all API responses.

    The client automatically handles token refresh when the API returns 401.

    Example:
        config = get_config()
        async with WhoopSyncClient(config) as client:
            profile = await client.get_profile()
            print(f"Hello, {profile.first_name}!")

    Attributes:
        config: Configuration containing OAuth credentials and paths.
        auth_manager: AuthManager for handling authentication.
    """

    def __init__(
        self,
        config: Config | None = None,
        profile_path: str | Path | None = None,
    ) -> None:
        """Initialize the WhoopSyncClient.

        Args:
            config: Configuration object. If not provided, will be loaded
                using get_config() with the optional profile_path.
            profile_path: Path to the profile directory. Only used if
                config is not provided.

        Raises:
            ValueError: If config is missing required OAuth credentials.
        """
        if config is None:
            config = get_config(profile_path=profile_path)

        if not config.is_configured():
            raise ValueError(
                "OAuth credentials required. Set WHOOP_CLIENT_ID and WHOOP_CLIENT_SECRET "
                "environment variables or configure via config.json"
            )

        self.config = config
        self.auth_manager = AuthManager(config)
        self._client: WhoopClient | None = None
        self._token: OAuthToken | None = None

    async def _ensure_client(self) -> WhoopClient:
        """Ensure the whoopy client is initialized with a valid token.

        Returns:
            Initialized WhoopClient.

        Raises:
            NotAuthenticatedError: If no valid token is available.
        """
        if self._client is not None:
            return self._client

        # Try to get a valid token
        self._token = await self.auth_manager.get_valid_token()

        if self._token is None:
            raise NotAuthenticatedError(
                "No authentication token found. Run 'whoop-sync login' to authenticate."
            )

        # Create whoopy client with our token
        self._client = WhoopClient.from_token(
            access_token=self._token.access_token,
            expires_in=self._token.expires_in,
            refresh_token=self._token.refresh_token,
            scopes=self._token.scopes,
            client_id=self.config.client_id,
            client_secret=self.config.client_secret,
        )

        return self._client

    async def _handle_token_refresh(self) -> None:
        """Handle token refresh after 401 error.

        Refreshes the token and reinitializes the client.

        Raises:
            TokenRefreshError: If token refresh fails.
        """
        if self._token is None:
            raise NotAuthenticatedError("No token to refresh")

        logger.info("Token expired, refreshing...")

        try:
            self._token = await self.auth_manager.refresh_token(self._token)
            self.auth_manager.save_token(self._token)

            # Close old client and create new one
            if self._client is not None:
                self._client.close()

            self._client = WhoopClient.from_token(
                access_token=self._token.access_token,
                expires_in=self._token.expires_in,
                refresh_token=self._token.refresh_token,
                scopes=self._token.scopes,
                client_id=self.config.client_id,
                client_secret=self.config.client_secret,
            )

            logger.info("Token refreshed successfully")
        except TokenRefreshError:
            # Clear client state on refresh failure
            self._client = None
            self._token = None
            raise

    async def authenticate(
        self,
        open_browser: bool = True,
        timeout: float = 300,
    ) -> OAuthToken:
        """Perform OAuth2 authentication flow.

        This should be called when the user needs to log in for the first time
        or when token refresh fails.

        Args:
            open_browser: Whether to automatically open the browser.
            timeout: Maximum time to wait for callback in seconds.

        Returns:
            OAuthToken containing access and refresh tokens.
        """
        self._token = await self.auth_manager.authenticate(
            open_browser=open_browser,
            timeout=timeout,
            save_token=True,
        )

        # Reset client so it will be recreated with new token
        if self._client is not None:
            self._client.close()
            self._client = None

        return self._token

    def close(self) -> None:
        """Close the client and release resources."""
        if self._client is not None:
            self._client.close()
            self._client = None

    async def __aenter__(self) -> WhoopSyncClient:
        """Async context manager entry."""
        await self._ensure_client()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Async context manager exit."""
        self.close()

    # =========================================================================
    # User Methods
    # =========================================================================

    async def get_profile(self) -> UserProfile:
        """Get the current user's profile.

        Returns:
            UserProfile with user information.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_profile = client.user.get_profile()
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_profile = client.user.get_profile()

        return UserProfile(
            user_id=whoopy_profile.user_id,
            email=whoopy_profile.email,
            first_name=whoopy_profile.first_name,
            last_name=whoopy_profile.last_name,
        )

    async def get_body_measurement(self) -> BodyMeasurement:
        """Get the current user's body measurements.

        Returns:
            BodyMeasurement with height, weight, and max heart rate.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_measurement = client.user.get_body_measurements()
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_measurement = client.user.get_body_measurements()

        return BodyMeasurement(
            height_meter=whoopy_measurement.height_meter,
            weight_kilogram=whoopy_measurement.weight_kilogram,
            max_heart_rate=whoopy_measurement.max_heart_rate,
        )

    # =========================================================================
    # Cycle Methods
    # =========================================================================

    async def get_cycles(
        self,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
        limit: int | None = None,
    ) -> list[Cycle]:
        """Get physiological cycles.

        Args:
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).
            limit: Maximum number of records to return. If None, returns all.

        Returns:
            List of Cycle objects.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_cycles = client.cycles.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_cycles = client.cycles.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except ResourceNotFoundError:
            # No cycle data available for the date range
            logger.debug("No cycle data found")
            return []

        return [
            Cycle(
                id=c.id,
                user_id=c.user_id,
                created_at=c.created_at,
                updated_at=c.updated_at,
                start=c.start,
                end=c.end,
                timezone_offset=c.timezone_offset,
                score_state=_convert_score_state(c.score_state),
                score=_convert_cycle_score(c.score),
            )
            for c in whoopy_cycles
        ]

    # =========================================================================
    # Recovery Methods
    # =========================================================================

    async def get_recoveries(
        self,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
        limit: int | None = None,
    ) -> list[Recovery]:
        """Get recovery data.

        Args:
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).
            limit: Maximum number of records to return. If None, returns all.

        Returns:
            List of Recovery objects.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_recoveries = client.recovery.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_recoveries = client.recovery.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except ResourceNotFoundError:
            # No recovery data available
            logger.debug("No recovery data found")
            return []

        return [
            Recovery(
                cycle_id=r.cycle_id,
                sleep_id=str(r.sleep_id),
                user_id=r.user_id,
                created_at=r.created_at,
                updated_at=r.updated_at,
                score_state=_convert_score_state(r.score_state),
                score=_convert_recovery_score(r.score),
            )
            for r in whoopy_recoveries
        ]

    # =========================================================================
    # Sleep Methods
    # =========================================================================

    async def get_sleeps(
        self,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
        limit: int | None = None,
    ) -> list[Sleep]:
        """Get sleep data.

        Note: The whoopy API doesn't provide cycle_id for sleep records.
        The returned Sleep objects will have cycle_id set to 0. Use
        get_sleep_for_cycle() if you need the cycle association.

        Args:
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).
            limit: Maximum number of records to return. If None, returns all.

        Returns:
            List of Sleep objects.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_sleeps = client.sleep.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_sleeps = client.sleep.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except ResourceNotFoundError:
            # No sleep data available for the date range
            logger.debug("No sleep data found")
            return []

        return [
            Sleep(
                id=str(s.id),
                cycle_id=None,  # Not available from whoopy sleep endpoint
                v1_id=s.v1_id or 0,
                user_id=s.user_id,
                created_at=s.created_at,
                updated_at=s.updated_at,
                start=s.start,
                end=s.end,
                timezone_offset=s.timezone_offset,
                nap=s.nap,
                score_state=_convert_score_state(s.score_state),
                score=_convert_sleep_score(s.score),
            )
            for s in whoopy_sleeps
        ]

    async def get_sleep_for_cycle(self, cycle_id: int) -> Sleep:
        """Get sleep data for a specific cycle.

        Args:
            cycle_id: The cycle ID to get sleep for.

        Returns:
            Sleep object with the cycle_id populated.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_sleep = client.cycles.get_sleep(cycle_id)
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_sleep = client.cycles.get_sleep(cycle_id)

        return Sleep(
            id=str(whoopy_sleep.id),
            cycle_id=cycle_id,
            v1_id=whoopy_sleep.v1_id or 0,
            user_id=whoopy_sleep.user_id,
            created_at=whoopy_sleep.created_at,
            updated_at=whoopy_sleep.updated_at,
            start=whoopy_sleep.start,
            end=whoopy_sleep.end,
            timezone_offset=whoopy_sleep.timezone_offset,
            nap=whoopy_sleep.nap,
            score_state=_convert_score_state(whoopy_sleep.score_state),
            score=_convert_sleep_score(whoopy_sleep.score),
        )

    # =========================================================================
    # Workout Methods
    # =========================================================================

    async def get_workouts(
        self,
        start: str | datetime | None = None,
        end: str | datetime | None = None,
        limit: int | None = None,
    ) -> list[Workout]:
        """Get workout data.

        Args:
            start: Start date/time for filtering (inclusive).
            end: End date/time for filtering (inclusive).
            limit: Maximum number of records to return. If None, returns all.

        Returns:
            List of Workout objects.

        Raises:
            NotAuthenticatedError: If not authenticated.
            APIError: If the API request fails.
        """
        client = await self._ensure_client()

        try:
            whoopy_workouts = client.workouts.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except TokenExpiredError:
            await self._handle_token_refresh()
            client = await self._ensure_client()
            whoopy_workouts = client.workouts.get_all(
                start=start,
                end=end,
                max_records=limit,
            )
        except ResourceNotFoundError:
            # No workout data available for the date range
            logger.debug("No workout data found")
            return []

        return [
            Workout(
                id=str(w.id),
                v1_id=w.v1_id or 0,
                user_id=w.user_id,
                created_at=w.created_at,
                updated_at=w.updated_at,
                start=w.start,
                end=w.end,
                timezone_offset=w.timezone_offset,
                sport_id=w.sport_id or 0,
                sport_name=w.sport_name,
                score_state=_convert_score_state(w.score_state),
                score=_convert_workout_score(w.score),
            )
            for w in whoopy_workouts
        ]

    # =========================================================================
    # Utility Methods
    # =========================================================================

    @property
    def is_authenticated(self) -> bool:
        """Check if the client has a valid token.

        Note: This only checks if a token exists, not if it's still valid.
        """
        return self._token is not None or self.auth_manager.load_token() is not None

    async def get_token_info(self) -> dict[str, str | int | None]:
        """Get information about the current token.

        Returns:
            Dictionary with token information including:
            - is_expired: Whether the token is expired
            - expires_at: Token expiration time (ISO format)
            - scopes: List of granted scopes
        """
        if self._token is None:
            self._token = self.auth_manager.load_token()

        if self._token is None:
            return {
                "is_expired": True,
                "expires_at": None,
                "scopes": None,
            }

        return {
            "is_expired": self._token.is_expired,
            "expires_at": self._token.expires_at.isoformat(),
            "scopes": ",".join(self._token.scopes),
        }


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Exceptions
    "ClientError",
    "NotAuthenticatedError",
    "APIError",
    # Client
    "WhoopSyncClient",
]
