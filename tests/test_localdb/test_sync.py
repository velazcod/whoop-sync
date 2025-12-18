"""Tests for SyncManager."""

import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock, AsyncMock, patch, call

from whoop_sync.core.client import WhoopSyncClient, APIError
from whoop_sync.core.models import (
    UserProfile,
    BodyMeasurement,
    Cycle,
    CycleScore,
    ScoreState,
)
from whoop_sync.localdb.database import Database
from whoop_sync.localdb.sync import SyncManager, MetricType
from whoop_sync.localdb.schema import (
    TABLE_USERS,
    TABLE_BODY_MEASUREMENTS,
    TABLE_CYCLES,
)


@pytest.fixture
def mock_client():
    client = MagicMock(spec=WhoopSyncClient)
    client.get_profile = AsyncMock()
    client.get_body_measurement = AsyncMock()
    client.get_cycles = AsyncMock()
    client.get_recoveries = AsyncMock()
    client.get_sleeps = AsyncMock()
    client.get_workouts = AsyncMock()
    return client


@pytest.fixture
def mock_db():
    db = MagicMock(spec=Database)
    db.execute = AsyncMock()
    db.update_sync_status = AsyncMock()
    
    # Mock transaction context manager
    tx_context = AsyncMock()
    tx_context.__aenter__ = AsyncMock(return_value=None)
    tx_context.__aexit__ = AsyncMock(return_value=None)
    db.transaction = MagicMock(return_value=tx_context)
    
    return db


@pytest.fixture
def sync_manager(mock_client, mock_db):
    return SyncManager(mock_client, mock_db)


@pytest.mark.asyncio
async def test_sync_user(sync_manager, mock_client, mock_db):
    """Test syncing user profile."""
    # Setup mock return
    profile = UserProfile(
        user_id=123,
        email="test@example.com",
        first_name="Test",
        last_name="User",
    )
    mock_client.get_profile.return_value = profile

    # Run sync
    result = await sync_manager.sync_metric(MetricType.USER)

    # Verify
    assert result == 1
    mock_client.get_profile.assert_called_once()
    
    # Verify DB calls
    assert mock_db.transaction.called
    assert mock_db.execute.called
    assert mock_db.update_sync_status.called
    
    # Check SQL arguments
    args, _ = mock_db.execute.call_args
    sql = args[0]
    params = args[1]
    
    assert f"INSERT INTO {TABLE_USERS}" in sql
    assert params[0] == 123
    assert params[1] == "test@example.com"


@pytest.mark.asyncio
async def test_sync_body_measurement(sync_manager, mock_client, mock_db):
    """Test syncing body measurements."""
    # Setup mocks
    mock_client.get_profile.return_value = UserProfile(
        user_id=123, email="t@e.com", first_name="T", last_name="U"
    )
    mock_client.get_body_measurement.return_value = BodyMeasurement(
        height_meter=1.8,
        weight_kilogram=75.0,
        max_heart_rate=190,
    )

    # Run sync
    result = await sync_manager.sync_metric(MetricType.BODY_MEASUREMENT)

    # Verify
    assert result == 1
    mock_client.get_body_measurement.assert_called_once()
    
    # Verify DB calls
    args, _ = mock_db.execute.call_args
    sql = args[0]
    params = args[1]
    
    assert f"INSERT INTO {TABLE_BODY_MEASUREMENTS}" in sql
    assert params[0] == 123  # user_id
    assert params[1] == 1.8   # height
    assert params[2] == 75.0  # weight


@pytest.mark.asyncio
async def test_sync_cycles(sync_manager, mock_client, mock_db):
    """Test syncing cycles."""
    # Setup mocks
    now = datetime.now(timezone.utc)
    cycle = Cycle(
        id=101,
        user_id=123,
        created_at=now,
        updated_at=now,
        start=now,
        timezone_offset="-05:00",
        score_state=ScoreState.SCORED,
        score=CycleScore(
            strain=15.5,
            kilojoule=2000.0,
            average_heart_rate=140,
            max_heart_rate=180,
        )
    )
    mock_client.get_cycles.return_value = [cycle]

    # Run sync
    start_date = datetime(2024, 1, 1, tzinfo=timezone.utc)
    end_date = datetime(2024, 1, 31, tzinfo=timezone.utc)
    result = await sync_manager.sync_metric(MetricType.CYCLE, start=start_date, end=end_date)

    # Verify
    assert result == 1
    mock_client.get_cycles.assert_called_with(start=start_date, end=end_date)
    
    # Verify DB calls
    args, _ = mock_db.execute.call_args
    sql = args[0]
    params = args[1]
    
    assert f"INSERT INTO {TABLE_CYCLES}" in sql
    assert params[0] == 101  # id
    assert params[8] == 15.5 # strain


@pytest.mark.asyncio
async def test_sync_all(sync_manager, mock_client):
    """Test syncing all metrics."""
    # Setup mocks to return empty results/basic objects
    mock_client.get_profile.return_value = UserProfile(
        user_id=1, email="a", first_name="b", last_name="c"
    )
    mock_client.get_body_measurement.return_value = BodyMeasurement(
        height_meter=1, weight_kilogram=1, max_heart_rate=1
    )
    mock_client.get_cycles.return_value = []
    mock_client.get_recoveries.return_value = []
    mock_client.get_sleeps.return_value = []
    mock_client.get_workouts.return_value = []

    # Run sync
    results = await sync_manager.sync_all()

    # Verify
    assert len(results) == 6
    assert MetricType.USER in results
    assert MetricType.WORKOUT in results
    
    mock_client.get_profile.assert_called()
    mock_client.get_cycles.assert_called()
    mock_client.get_workouts.assert_called()


@pytest.mark.asyncio
async def test_rate_limit_retry(sync_manager, mock_client):
    """Test that 429 errors trigger retries."""
    # Mock get_profile to fail with 429 twice then succeed
    error_429 = APIError("Rate limited", status_code=429)
    profile = UserProfile(
        user_id=1, email="a", first_name="b", last_name="c"
    )
    
    mock_client.get_profile.side_effect = [error_429, error_429, profile]
    
    # We need to mock asyncio.sleep to avoid waiting in tests
    with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await sync_manager._sync_user()
        
        # Should have slept twice
        assert mock_sleep.call_count == 2
        # Should have called get_profile 3 times
        assert mock_client.get_profile.call_count == 3


@pytest.mark.asyncio
async def test_rate_limit_max_retries(sync_manager, mock_client):
    """Test that max retries raises exception."""
    error_429 = APIError("Rate limited", status_code=429)
    mock_client.get_profile.side_effect = error_429
    
    with patch("asyncio.sleep", new_callable=AsyncMock):
        with pytest.raises(APIError):
            await sync_manager._sync_user()
            
    # Should have tried initial + 5 retries = 6 times
    assert mock_client.get_profile.call_count == 6


@pytest.mark.asyncio
async def test_other_api_error(sync_manager, mock_client):
    """Test that non-429 errors are raised immediately."""
    error_500 = APIError("Server error", status_code=500)
    mock_client.get_profile.side_effect = error_500
    
    with pytest.raises(APIError):
        await sync_manager._sync_user()
        
    assert mock_client.get_profile.call_count == 1
