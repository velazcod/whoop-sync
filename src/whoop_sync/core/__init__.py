"""Core module for whoop-sync."""

from whoop_sync.core.auth import (
    AuthenticationError,
    AuthManager,
    OAuthCallbackError,
    OAuthServer,
    OAuthToken,
    TokenRefreshError,
)
from whoop_sync.core.client import (
    APIError,
    ClientError,
    NotAuthenticatedError,
    WhoopSyncClient,
)
from whoop_sync.core.config import Config, get_config
from whoop_sync.core.models import (
    BodyMeasurement,
    Cycle,
    CycleCollection,
    CycleScore,
    PaginatedResponse,
    Recovery,
    RecoveryCollection,
    RecoveryScore,
    ScoreState,
    Sleep,
    SleepCollection,
    SleepNeeded,
    SleepScore,
    SleepStageSummary,
    UserProfile,
    Workout,
    WorkoutCollection,
    WorkoutScore,
    ZoneDurations,
)

__all__ = [
    # Auth
    "AuthenticationError",
    "TokenRefreshError",
    "OAuthCallbackError",
    "OAuthToken",
    "OAuthServer",
    "AuthManager",
    # Client
    "ClientError",
    "NotAuthenticatedError",
    "APIError",
    "WhoopSyncClient",
    # Config
    "Config",
    "get_config",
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
