"""SQLite database connection and operations for WHOOP data.

This module provides async database management using aiosqlite,
including connection handling, schema migrations, and basic
query execution utilities.

Example:
    async with Database("health.db") as db:
        await db.initialize()
        rows = await db.fetch_all("SELECT * FROM users")
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import aiosqlite

from whoop_sync.localdb.schema import (
    ALL_SCHEMA_SQL,
    TABLE_SYNC_STATUS,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Base exception for database operations."""

    pass


class DatabaseConnectionError(DatabaseError):
    """Raised when database connection fails."""

    pass


class DatabaseQueryError(DatabaseError):
    """Raised when a query execution fails."""

    pass


class Database:
    """Async SQLite database manager for WHOOP data.

    Provides connection management, schema initialization, and
    query execution utilities using aiosqlite.

    Attributes:
        db_path: Path to the SQLite database file.
        connection: Active database connection (None if not connected).

    Example:
        # Using context manager (recommended)
        async with Database("health.db") as db:
            await db.initialize()
            users = await db.fetch_all("SELECT * FROM users")

        # Manual connection management
        db = Database("health.db")
        await db.connect()
        try:
            await db.initialize()
            users = await db.fetch_all("SELECT * FROM users")
        finally:
            await db.close()
    """

    def __init__(self, db_path: str | Path) -> None:
        """Initialize the database manager.

        Args:
            db_path: Path to the SQLite database file. Will be created
                if it doesn't exist.
        """
        self.db_path = Path(db_path)
        self._connection: aiosqlite.Connection | None = None

    @property
    def connection(self) -> aiosqlite.Connection | None:
        """Get the current database connection."""
        return self._connection

    @property
    def is_connected(self) -> bool:
        """Check if the database is connected."""
        return self._connection is not None

    async def connect(self) -> None:
        """Open a connection to the database.

        Creates the database file and parent directories if they don't exist.
        Enables foreign key support and WAL mode for better performance.

        Raises:
            DatabaseConnectionError: If connection fails.
        """
        if self._connection is not None:
            logger.debug("Database already connected")
            return

        try:
            # Ensure parent directory exists
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

            logger.debug(f"Connecting to database: {self.db_path}")
            self._connection = await aiosqlite.connect(self.db_path)

            # Enable foreign keys
            await self._connection.execute("PRAGMA foreign_keys = ON")

            # Enable WAL mode for better concurrent read performance
            await self._connection.execute("PRAGMA journal_mode = WAL")

            # Return rows as sqlite3.Row for dict-like access
            self._connection.row_factory = aiosqlite.Row

            logger.info(f"Connected to database: {self.db_path}")

        except Exception as e:
            logger.error(f"Failed to connect to database: {e}")
            raise DatabaseConnectionError(f"Failed to connect to {self.db_path}: {e}") from e

    async def close(self) -> None:
        """Close the database connection.

        Safe to call multiple times. Does nothing if already closed.
        """
        if self._connection is not None:
            logger.debug("Closing database connection")
            await self._connection.close()
            self._connection = None
            logger.info("Database connection closed")

    async def __aenter__(self) -> "Database":
        """Async context manager entry."""
        await self.connect()
        return self

    async def __aexit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Async context manager exit."""
        await self.close()

    def _ensure_connected(self) -> aiosqlite.Connection:
        """Ensure database is connected and return connection.

        Returns:
            Active database connection.

        Raises:
            DatabaseConnectionError: If not connected.
        """
        if self._connection is None:
            raise DatabaseConnectionError("Database not connected. Call connect() first.")
        return self._connection

    async def initialize(self) -> None:
        """Initialize the database schema.

        Creates all tables and indexes if they don't exist.
        Safe to call multiple times (uses CREATE IF NOT EXISTS).

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If schema creation fails.
        """
        conn = self._ensure_connected()

        logger.info("Initializing database schema")
        try:
            for sql in ALL_SCHEMA_SQL:
                await conn.execute(sql)
            await conn.commit()
            logger.info("Database schema initialized successfully")
        except Exception as e:
            logger.error(f"Failed to initialize schema: {e}")
            raise DatabaseQueryError(f"Failed to initialize schema: {e}") from e

    async def execute(
        self,
        sql: str,
        parameters: tuple[Any, ...] | dict[str, Any] | None = None,
    ) -> aiosqlite.Cursor:
        """Execute a SQL statement.

        Args:
            sql: SQL statement to execute.
            parameters: Optional parameters for the statement.

        Returns:
            Cursor from the executed statement.

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If execution fails.
        """
        conn = self._ensure_connected()

        try:
            if parameters is None:
                cursor = await conn.execute(sql)
            else:
                cursor = await conn.execute(sql, parameters)
            return cursor
        except Exception as e:
            logger.error(f"Query execution failed: {e}\nSQL: {sql}")
            raise DatabaseQueryError(f"Query execution failed: {e}") from e

    async def execute_many(
        self,
        sql: str,
        parameters: list[tuple[Any, ...]] | list[dict[str, Any]],
    ) -> None:
        """Execute a SQL statement with multiple parameter sets.

        Useful for bulk inserts/updates.

        Args:
            sql: SQL statement to execute.
            parameters: List of parameter sets.

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If execution fails.
        """
        conn = self._ensure_connected()

        try:
            await conn.executemany(sql, parameters)
        except Exception as e:
            logger.error(f"Bulk execution failed: {e}\nSQL: {sql}")
            raise DatabaseQueryError(f"Bulk execution failed: {e}") from e

    async def commit(self) -> None:
        """Commit the current transaction.

        Raises:
            DatabaseConnectionError: If not connected.
        """
        conn = self._ensure_connected()
        await conn.commit()

    async def rollback(self) -> None:
        """Rollback the current transaction.

        Raises:
            DatabaseConnectionError: If not connected.
        """
        conn = self._ensure_connected()
        await conn.rollback()

    async def fetch_one(
        self,
        sql: str,
        parameters: tuple[Any, ...] | dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Fetch a single row from the database.

        Args:
            sql: SQL query to execute.
            parameters: Optional parameters for the query.

        Returns:
            Row as a dictionary, or None if no row found.

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If query fails.
        """
        cursor = await self.execute(sql, parameters)
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def fetch_all(
        self,
        sql: str,
        parameters: tuple[Any, ...] | dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch all rows from a query.

        Args:
            sql: SQL query to execute.
            parameters: Optional parameters for the query.

        Returns:
            List of rows as dictionaries.

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If query fails.
        """
        cursor = await self.execute(sql, parameters)
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def fetch_value(
        self,
        sql: str,
        parameters: tuple[Any, ...] | dict[str, Any] | None = None,
    ) -> Any:
        """Fetch a single value from the database.

        Useful for COUNT, MAX, etc. queries.

        Args:
            sql: SQL query to execute.
            parameters: Optional parameters for the query.

        Returns:
            The first column of the first row, or None.

        Raises:
            DatabaseConnectionError: If not connected.
            DatabaseQueryError: If query fails.
        """
        cursor = await self.execute(sql, parameters)
        row = await cursor.fetchone()
        return row[0] if row else None

    async def table_exists(self, table_name: str) -> bool:
        """Check if a table exists in the database.

        Args:
            table_name: Name of the table to check.

        Returns:
            True if the table exists, False otherwise.
        """
        result = await self.fetch_value(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        )
        return result > 0

    async def get_table_info(self, table_name: str) -> list[dict[str, Any]]:
        """Get column information for a table.

        Args:
            table_name: Name of the table.

        Returns:
            List of column info dictionaries with keys:
            cid, name, type, notnull, dflt_value, pk
        """
        return await self.fetch_all(f"PRAGMA table_info({table_name})")

    async def get_index_info(self, table_name: str) -> list[dict[str, Any]]:
        """Get index information for a table.

        Args:
            table_name: Name of the table.

        Returns:
            List of index info dictionaries.
        """
        return await self.fetch_all(f"PRAGMA index_list({table_name})")

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[None]:
        """Context manager for database transactions.

        Automatically commits on success or rolls back on exception.

        Example:
            async with db.transaction():
                await db.execute("INSERT INTO users ...")
                await db.execute("INSERT INTO profiles ...")
                # Auto-commits if no exception

        Yields:
            None

        Raises:
            DatabaseConnectionError: If not connected.
        """
        self._ensure_connected()
        try:
            yield
            await self.commit()
        except Exception:
            await self.rollback()
            raise

    # =========================================================================
    # Sync Status Operations
    # =========================================================================

    async def get_sync_status(self, metric_type: str) -> dict[str, Any] | None:
        """Get the sync status for a metric type.

        Args:
            metric_type: Type of metric (e.g., 'cycle', 'sleep').

        Returns:
            Sync status record or None if never synced.
        """
        return await self.fetch_one(
            f"SELECT * FROM {TABLE_SYNC_STATUS} WHERE metric_type = ?",
            (metric_type,),
        )

    async def update_sync_status(
        self,
        metric_type: str,
        last_record_updated_at: datetime | None = None,
        records_synced: int = 0,
    ) -> None:
        """Update or insert sync status for a metric type.

        Args:
            metric_type: Type of metric (e.g., 'cycle', 'sleep').
            last_record_updated_at: Timestamp of the last record's updated_at.
            records_synced: Number of records synced in this operation.
        """
        now = datetime.now(UTC).isoformat()

        await self.execute(
            f"""
            INSERT INTO {TABLE_SYNC_STATUS} 
                (metric_type, last_sync_at, last_record_updated_at, records_synced, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(metric_type) DO UPDATE SET
                last_sync_at = excluded.last_sync_at,
                last_record_updated_at = COALESCE(excluded.last_record_updated_at, last_record_updated_at),
                records_synced = records_synced + excluded.records_synced,
                updated_at = excluded.updated_at
            """,
            (
                metric_type,
                now,
                last_record_updated_at.isoformat() if last_record_updated_at else None,
                records_synced,
                now,
            ),
        )
        await self.commit()

    async def get_all_sync_status(self) -> dict[str, dict[str, Any]]:
        """Get sync status for all metric types.

        Returns:
            Dictionary mapping metric type to sync status.
        """
        rows = await self.fetch_all(f"SELECT * FROM {TABLE_SYNC_STATUS}")
        return {row["metric_type"]: row for row in rows}

    async def reset_sync_status(self, metric_type: str | None = None) -> None:
        """Reset sync status for a metric type or all types.

        Args:
            metric_type: Specific type to reset, or None for all.
        """
        if metric_type:
            await self.execute(
                f"DELETE FROM {TABLE_SYNC_STATUS} WHERE metric_type = ?",
                (metric_type,),
            )
        else:
            await self.execute(f"DELETE FROM {TABLE_SYNC_STATUS}")
        await self.commit()


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    "Database",
    "DatabaseError",
    "DatabaseConnectionError",
    "DatabaseQueryError",
]
