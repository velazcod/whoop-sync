"""Tests for the localdb database module.

Tests cover:
- Database connection and lifecycle
- Schema initialization
- Query execution methods
- Sync status tracking
- Transaction management
"""

from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import pytest

from whoop_sync.localdb import (
    Database,
    DatabaseConnectionError,
    DatabaseQueryError,
    TABLE_BODY_MEASUREMENTS,
    TABLE_CYCLES,
    TABLE_RECOVERIES,
    TABLE_SLEEPS,
    TABLE_SYNC_STATUS,
    TABLE_USERS,
    TABLE_WORKOUTS,
)
from whoop_sync.localdb.schema import METRIC_TYPE_CYCLE, METRIC_TYPE_SLEEP


@pytest.fixture
def temp_db_path() -> Path:
    """Create a temporary database path."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        return Path(f.name)


@pytest.fixture
async def initialized_db(temp_db_path: Path) -> Database:
    """Create and initialize a database for testing."""
    db = Database(temp_db_path)
    await db.connect()
    await db.initialize()
    yield db
    await db.close()


class TestDatabaseConnection:
    """Tests for database connection lifecycle."""

    @pytest.mark.asyncio
    async def test_connect_creates_database_file(self, temp_db_path: Path) -> None:
        """Test that connect creates the database file."""
        # Remove the temp file so we can test creation
        temp_db_path.unlink()
        assert not temp_db_path.exists()

        db = Database(temp_db_path)
        await db.connect()

        assert temp_db_path.exists()
        assert db.is_connected
        await db.close()

    @pytest.mark.asyncio
    async def test_connect_creates_parent_directories(self) -> None:
        """Test that connect creates parent directories if needed."""
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "subdir" / "nested" / "test.db"
            assert not db_path.parent.exists()

            db = Database(db_path)
            await db.connect()

            assert db_path.parent.exists()
            assert db_path.exists()
            await db.close()

    @pytest.mark.asyncio
    async def test_connect_is_idempotent(self, temp_db_path: Path) -> None:
        """Test that calling connect multiple times is safe."""
        db = Database(temp_db_path)
        await db.connect()
        await db.connect()  # Should not raise

        assert db.is_connected
        await db.close()

    @pytest.mark.asyncio
    async def test_close_is_idempotent(self, temp_db_path: Path) -> None:
        """Test that calling close multiple times is safe."""
        db = Database(temp_db_path)
        await db.connect()
        await db.close()
        await db.close()  # Should not raise

        assert not db.is_connected

    @pytest.mark.asyncio
    async def test_context_manager(self, temp_db_path: Path) -> None:
        """Test async context manager usage."""
        async with Database(temp_db_path) as db:
            assert db.is_connected
            await db.initialize()

        assert not db.is_connected

    @pytest.mark.asyncio
    async def test_foreign_keys_enabled(self, temp_db_path: Path) -> None:
        """Test that foreign keys are enabled."""
        async with Database(temp_db_path) as db:
            result = await db.fetch_value("PRAGMA foreign_keys")
            assert result == 1

    @pytest.mark.asyncio
    async def test_wal_mode_enabled(self, temp_db_path: Path) -> None:
        """Test that WAL journal mode is enabled."""
        async with Database(temp_db_path) as db:
            result = await db.fetch_value("PRAGMA journal_mode")
            assert result.lower() == "wal"


class TestSchemaInitialization:
    """Tests for database schema initialization."""

    @pytest.mark.asyncio
    async def test_initialize_creates_all_tables(
        self, initialized_db: Database
    ) -> None:
        """Test that initialize creates all expected tables."""
        expected_tables = [
            TABLE_USERS,
            TABLE_BODY_MEASUREMENTS,
            TABLE_CYCLES,
            TABLE_RECOVERIES,
            TABLE_SLEEPS,
            TABLE_WORKOUTS,
            TABLE_SYNC_STATUS,
        ]

        for table_name in expected_tables:
            assert await initialized_db.table_exists(table_name), (
                f"Table {table_name} should exist"
            )

    @pytest.mark.asyncio
    async def test_initialize_is_idempotent(self, initialized_db: Database) -> None:
        """Test that calling initialize multiple times is safe."""
        await initialized_db.initialize()  # Second call should not raise
        assert await initialized_db.table_exists(TABLE_USERS)

    @pytest.mark.asyncio
    async def test_users_table_structure(self, initialized_db: Database) -> None:
        """Test the users table has correct columns."""
        columns = await initialized_db.get_table_info(TABLE_USERS)
        column_names = {col["name"] for col in columns}

        expected_columns = {
            "user_id",
            "email",
            "first_name",
            "last_name",
            "created_at",
            "updated_at",
        }
        assert column_names == expected_columns

    @pytest.mark.asyncio
    async def test_cycles_table_structure(self, initialized_db: Database) -> None:
        """Test the cycles table has correct columns."""
        columns = await initialized_db.get_table_info(TABLE_CYCLES)
        column_names = {col["name"] for col in columns}

        expected_columns = {
            "id",
            "user_id",
            "created_at",
            "updated_at",
            "start",
            "end",
            "timezone_offset",
            "score_state",
            "strain",
            "kilojoule",
            "average_heart_rate",
            "max_heart_rate",
        }
        assert column_names == expected_columns

    @pytest.mark.asyncio
    async def test_sleeps_table_structure(self, initialized_db: Database) -> None:
        """Test the sleeps table has correct columns."""
        columns = await initialized_db.get_table_info(TABLE_SLEEPS)
        column_names = {col["name"] for col in columns}

        # Check for key columns (not exhaustive)
        assert "id" in column_names
        assert "cycle_id" in column_names
        assert "user_id" in column_names
        assert "nap" in column_names
        assert "total_in_bed_time_milli" in column_names
        assert "sleep_performance_percentage" in column_names

    @pytest.mark.asyncio
    async def test_workouts_table_structure(self, initialized_db: Database) -> None:
        """Test the workouts table has correct columns."""
        columns = await initialized_db.get_table_info(TABLE_WORKOUTS)
        column_names = {col["name"] for col in columns}

        # Check for key columns
        assert "id" in column_names
        assert "user_id" in column_names
        assert "sport_id" in column_names
        assert "sport_name" in column_names
        assert "zone_zero_milli" in column_names

    @pytest.mark.asyncio
    async def test_cycles_has_indexes(self, initialized_db: Database) -> None:
        """Test that cycles table has expected indexes."""
        indexes = await initialized_db.get_index_info(TABLE_CYCLES)
        index_names = {idx["name"] for idx in indexes}

        assert "idx_cycles_user_start" in index_names
        assert "idx_cycles_start" in index_names


class TestQueryExecution:
    """Tests for query execution methods."""

    @pytest.mark.asyncio
    async def test_execute_requires_connection(self, temp_db_path: Path) -> None:
        """Test that execute raises error when not connected."""
        db = Database(temp_db_path)

        with pytest.raises(DatabaseConnectionError):
            await db.execute("SELECT 1")

    @pytest.mark.asyncio
    async def test_fetch_one_returns_dict(self, initialized_db: Database) -> None:
        """Test that fetch_one returns a dictionary."""
        # Insert test data
        await initialized_db.execute(
            "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
            (1, "test@example.com", "Test", "User"),
        )
        await initialized_db.commit()

        result = await initialized_db.fetch_one(
            "SELECT * FROM users WHERE user_id = ?", (1,)
        )

        assert result is not None
        assert isinstance(result, dict)
        assert result["user_id"] == 1
        assert result["email"] == "test@example.com"

    @pytest.mark.asyncio
    async def test_fetch_one_returns_none_when_no_match(
        self, initialized_db: Database
    ) -> None:
        """Test that fetch_one returns None when no row matches."""
        result = await initialized_db.fetch_one(
            "SELECT * FROM users WHERE user_id = ?", (999,)
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_fetch_all_returns_list_of_dicts(
        self, initialized_db: Database
    ) -> None:
        """Test that fetch_all returns a list of dictionaries."""
        # Insert test data
        await initialized_db.execute(
            "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
            (1, "user1@example.com", "User", "One"),
        )
        await initialized_db.execute(
            "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
            (2, "user2@example.com", "User", "Two"),
        )
        await initialized_db.commit()

        results = await initialized_db.fetch_all("SELECT * FROM users ORDER BY user_id")

        assert len(results) == 2
        assert all(isinstance(row, dict) for row in results)
        assert results[0]["user_id"] == 1
        assert results[1]["user_id"] == 2

    @pytest.mark.asyncio
    async def test_fetch_all_returns_empty_list_when_no_matches(
        self, initialized_db: Database
    ) -> None:
        """Test that fetch_all returns empty list when no rows match."""
        results = await initialized_db.fetch_all("SELECT * FROM users")
        assert results == []

    @pytest.mark.asyncio
    async def test_fetch_value(self, initialized_db: Database) -> None:
        """Test that fetch_value returns a single value."""
        # Insert test data
        await initialized_db.execute(
            "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
            (1, "test@example.com", "Test", "User"),
        )
        await initialized_db.commit()

        count = await initialized_db.fetch_value("SELECT COUNT(*) FROM users")
        assert count == 1

    @pytest.mark.asyncio
    async def test_execute_many(self, initialized_db: Database) -> None:
        """Test bulk insert with execute_many."""
        users = [
            (1, "user1@example.com", "User", "One"),
            (2, "user2@example.com", "User", "Two"),
            (3, "user3@example.com", "User", "Three"),
        ]

        await initialized_db.execute_many(
            "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
            users,
        )
        await initialized_db.commit()

        count = await initialized_db.fetch_value("SELECT COUNT(*) FROM users")
        assert count == 3


class TestTransactions:
    """Tests for transaction management."""

    @pytest.mark.asyncio
    async def test_transaction_commits_on_success(
        self, initialized_db: Database
    ) -> None:
        """Test that transaction commits when no exception occurs."""
        async with initialized_db.transaction():
            await initialized_db.execute(
                "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
                (1, "test@example.com", "Test", "User"),
            )

        # Data should be committed
        count = await initialized_db.fetch_value("SELECT COUNT(*) FROM users")
        assert count == 1

    @pytest.mark.asyncio
    async def test_transaction_rolls_back_on_exception(
        self, initialized_db: Database
    ) -> None:
        """Test that transaction rolls back on exception."""
        try:
            async with initialized_db.transaction():
                await initialized_db.execute(
                    "INSERT INTO users (user_id, email, first_name, last_name) VALUES (?, ?, ?, ?)",
                    (1, "test@example.com", "Test", "User"),
                )
                raise ValueError("Test error")
        except ValueError:
            pass

        # Data should be rolled back
        count = await initialized_db.fetch_value("SELECT COUNT(*) FROM users")
        assert count == 0


class TestSyncStatus:
    """Tests for sync status tracking."""

    @pytest.mark.asyncio
    async def test_get_sync_status_returns_none_initially(
        self, initialized_db: Database
    ) -> None:
        """Test that get_sync_status returns None for never-synced metrics."""
        result = await initialized_db.get_sync_status(METRIC_TYPE_CYCLE)
        assert result is None

    @pytest.mark.asyncio
    async def test_update_sync_status_creates_new_record(
        self, initialized_db: Database
    ) -> None:
        """Test that update_sync_status creates a new sync status record."""
        now = datetime.now(UTC)
        await initialized_db.update_sync_status(
            METRIC_TYPE_CYCLE,
            last_record_updated_at=now,
            records_synced=10,
        )

        result = await initialized_db.get_sync_status(METRIC_TYPE_CYCLE)

        assert result is not None
        assert result["metric_type"] == METRIC_TYPE_CYCLE
        assert result["records_synced"] == 10
        assert result["last_record_updated_at"] == now.isoformat()

    @pytest.mark.asyncio
    async def test_update_sync_status_accumulates_records(
        self, initialized_db: Database
    ) -> None:
        """Test that update_sync_status accumulates record counts."""
        await initialized_db.update_sync_status(METRIC_TYPE_CYCLE, records_synced=10)
        await initialized_db.update_sync_status(METRIC_TYPE_CYCLE, records_synced=5)

        result = await initialized_db.get_sync_status(METRIC_TYPE_CYCLE)

        assert result is not None
        assert result["records_synced"] == 15

    @pytest.mark.asyncio
    async def test_get_all_sync_status(self, initialized_db: Database) -> None:
        """Test getting all sync statuses."""
        await initialized_db.update_sync_status(METRIC_TYPE_CYCLE, records_synced=10)
        await initialized_db.update_sync_status(METRIC_TYPE_SLEEP, records_synced=20)

        all_status = await initialized_db.get_all_sync_status()

        assert METRIC_TYPE_CYCLE in all_status
        assert METRIC_TYPE_SLEEP in all_status
        assert all_status[METRIC_TYPE_CYCLE]["records_synced"] == 10
        assert all_status[METRIC_TYPE_SLEEP]["records_synced"] == 20

    @pytest.mark.asyncio
    async def test_reset_sync_status_single_metric(
        self, initialized_db: Database
    ) -> None:
        """Test resetting sync status for a single metric."""
        await initialized_db.update_sync_status(METRIC_TYPE_CYCLE, records_synced=10)
        await initialized_db.update_sync_status(METRIC_TYPE_SLEEP, records_synced=20)

        await initialized_db.reset_sync_status(METRIC_TYPE_CYCLE)

        assert await initialized_db.get_sync_status(METRIC_TYPE_CYCLE) is None
        assert await initialized_db.get_sync_status(METRIC_TYPE_SLEEP) is not None

    @pytest.mark.asyncio
    async def test_reset_sync_status_all_metrics(
        self, initialized_db: Database
    ) -> None:
        """Test resetting sync status for all metrics."""
        await initialized_db.update_sync_status(METRIC_TYPE_CYCLE, records_synced=10)
        await initialized_db.update_sync_status(METRIC_TYPE_SLEEP, records_synced=20)

        await initialized_db.reset_sync_status()

        assert await initialized_db.get_sync_status(METRIC_TYPE_CYCLE) is None
        assert await initialized_db.get_sync_status(METRIC_TYPE_SLEEP) is None


class TestTableInfo:
    """Tests for table introspection methods."""

    @pytest.mark.asyncio
    async def test_table_exists_returns_true_for_existing_table(
        self, initialized_db: Database
    ) -> None:
        """Test table_exists returns True for existing tables."""
        assert await initialized_db.table_exists(TABLE_USERS) is True

    @pytest.mark.asyncio
    async def test_table_exists_returns_false_for_nonexistent_table(
        self, initialized_db: Database
    ) -> None:
        """Test table_exists returns False for nonexistent tables."""
        assert await initialized_db.table_exists("nonexistent_table") is False

    @pytest.mark.asyncio
    async def test_get_table_info_returns_column_details(
        self, initialized_db: Database
    ) -> None:
        """Test get_table_info returns column details."""
        columns = await initialized_db.get_table_info(TABLE_USERS)

        assert len(columns) > 0
        # Check column info structure
        first_col = columns[0]
        assert "name" in first_col
        assert "type" in first_col
        assert "notnull" in first_col
        assert "pk" in first_col
