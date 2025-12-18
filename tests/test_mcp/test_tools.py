"""Tests for MCP tools."""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncGenerator

import pytest

from whoop_sync.localdb.database import Database
from whoop_sync.mcp.tools import (
    get_database_schema,
    get_hrv_trends,
    get_recovery_summary,
    get_sleep_analysis,
    get_strain_trends,
    get_workout_summary,
    query_health_data,
)


@pytest.fixture
async def initialized_db() -> AsyncGenerator[Database, None]:
    """Create and initialize a database for testing with sample data."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = Path(f.name)
    
    db = Database(db_path)
    await db.connect()
    await db.initialize()
    
    # Insert sample data
    # Users
    await db.execute(
        "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
        (1, "test@example.com", "Test", "User"),
    )
    
    today = datetime.now(timezone.utc)
    
    # Cycles & Recoveries (7 days)
    for i in range(7):
        date = today - timedelta(days=i)
        date_str = date.isoformat()
        cycle_id = 100 + i
        
        await db.execute(
            """
            INSERT INTO cycles (id, user_id, created_at, updated_at, start, end, timezone_offset, score_state, strain) 
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cycle_id, 1, date_str, date_str, date_str, date_str, "+00:00", "SCORED", 10.0 + i),
        )
        
        await db.execute(
            """
            INSERT INTO recoveries (cycle_id, sleep_id, user_id, created_at, updated_at, score_state, recovery_score, resting_heart_rate, hrv_rmssd_milli)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (cycle_id, f"sleep-{i}", 1, date_str, date_str, "SCORED", 50 + i * 2, 60 - i, 40.0 + i),
        )

    # Sleeps (7 days)
    for i in range(7):
        date = today - timedelta(days=i)
        date_str = date.isoformat()
        
        await db.execute(
            """
            INSERT INTO sleeps (id, cycle_id, v1_id, user_id, created_at, updated_at, start, end, timezone_offset, nap, score_state, 
            total_in_bed_time_milli, sleep_efficiency_percentage, sleep_performance_percentage, 
            total_rem_sleep_time_milli, total_slow_wave_sleep_time_milli, total_light_sleep_time_milli)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (f"sleep-{i}", 100 + i, 1000 + i, 1, date_str, date_str, date_str, date_str, "+00:00", 0, "SCORED",
             28800000, 90.0, 95.0, 7200000, 7200000, 14400000), # 8h bed, 2h REM, 2h SWS, 4h Light
        )

    # Workouts (2 running, 1 cycling)
    # Running
    await db.execute(
        """
        INSERT INTO workouts (id, v1_id, user_id, created_at, updated_at, start, end, timezone_offset, sport_id, sport_name, score_state, strain, kilojoule, average_heart_rate)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("run-1", 2001, 1, today.isoformat(), today.isoformat(), today.isoformat(), today.isoformat(), "+00:00", 0, "Running", "SCORED", 12.0, 500, 140),
    )
    yesterday = (today - timedelta(days=1)).isoformat()
    await db.execute(
        """
        INSERT INTO workouts (id, v1_id, user_id, created_at, updated_at, start, end, timezone_offset, sport_id, sport_name, score_state, strain, kilojoule, average_heart_rate)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("run-2", 2002, 1, yesterday, yesterday, yesterday, yesterday, "+00:00", 0, "Running", "SCORED", 13.0, 550, 145),
    )
    # Cycling
    two_days_ago = (today - timedelta(days=2)).isoformat()
    await db.execute(
        """
        INSERT INTO workouts (id, v1_id, user_id, created_at, updated_at, start, end, timezone_offset, sport_id, sport_name, score_state, strain, kilojoule, average_heart_rate)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        ("cycle-1", 2003, 1, two_days_ago, two_days_ago, two_days_ago, two_days_ago, "+00:00", 1, "Cycling", "SCORED", 15.0, 800, 130),
    )
    
    await db.commit()
    
    yield db
    
    await db.close()
    db_path.unlink()


@pytest.mark.asyncio
async def test_query_health_data_select(initialized_db: Database) -> None:
    """Test executing a valid SELECT query."""
    result = await query_health_data(initialized_db, "SELECT * FROM users")
    assert "Found 1 rows" in result
    assert "user_id, email, first_name, last_name" in result
    assert "1, test@example.com, Test, User" in result


@pytest.mark.asyncio
async def test_query_health_data_invalid_query(initialized_db: Database) -> None:
    """Test executing a non-SELECT query."""
    result = await query_health_data(initialized_db, "INSERT INTO users VALUES (2, ...)")
    assert "Error: Only SELECT queries are allowed" in result


@pytest.mark.asyncio
async def test_query_health_data_no_results(initialized_db: Database) -> None:
    """Test query with no results."""
    result = await query_health_data(initialized_db, "SELECT * FROM users WHERE user_id = 999")
    assert "No results found" in result


@pytest.mark.asyncio
async def test_get_recovery_summary(initialized_db: Database) -> None:
    """Test recovery summary calculation."""
    result = await get_recovery_summary(initialized_db, days=7)
    assert "Recovery Summary (7 days)" in result
    assert "Recovery Score:" in result
    assert "Average HRV:" in result
    assert "Average RHR:" in result


@pytest.mark.asyncio
async def test_get_sleep_analysis(initialized_db: Database) -> None:
    """Test sleep analysis calculation."""
    result = await get_sleep_analysis(initialized_db, days=7)
    assert "Sleep Analysis (7 nights)" in result
    assert "Avg Duration:    8.0 hrs" in result
    assert "Avg Efficiency:  90.0%" in result
    assert "REM:   2.0 hrs" in result
    assert "SWS:   2.0 hrs" in result
    assert "Light: 4.0 hrs" in result


@pytest.mark.asyncio
async def test_get_workout_summary(initialized_db: Database) -> None:
    """Test workout summary."""
    result = await get_workout_summary(initialized_db)
    assert "Workout Summary" in result
    assert "Total Workouts: 3" in result
    assert "Running:" in result
    assert "Count: 2" in result
    assert "Cycling:" in result
    assert "Count: 1" in result


@pytest.mark.asyncio
async def test_get_workout_summary_filter(initialized_db: Database) -> None:
    """Test workout summary with filter."""
    result = await get_workout_summary(initialized_db, sport_name="Run")
    assert "Running:" in result
    assert "Cycling" not in result


@pytest.mark.asyncio
async def test_get_strain_trends(initialized_db: Database) -> None:
    """Test strain trends."""
    result = await get_strain_trends(initialized_db, days=7)
    assert "Strain Trends (Last 7 days)" in result
    # Should see strains around 10.0-16.0 based on sample data loop
    # Strains were 10.0 + i, so 10.0 to 16.0
    assert "10.0" in result


@pytest.mark.asyncio
async def test_get_hrv_trends(initialized_db: Database) -> None:
    """Test HRV trends."""
    result = await get_hrv_trends(initialized_db, days=7)
    assert "HRV Trends (Last 7 days)" in result
    # HRV was 40.0 + i, so 40.0 to 46.0
    assert "40.0 ms" in result


@pytest.mark.asyncio
async def test_get_database_schema(initialized_db: Database) -> None:
    """Test schema information."""
    result = await get_database_schema(initialized_db)
    assert "Database Schema" in result
    assert "Table: users" in result
    assert "Table: cycles" in result
    assert "user_id: INTEGER" in result
