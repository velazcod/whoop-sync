"""LocalDB module for SQLite storage and sync.

This module provides local SQLite database storage for WHOOP health data,
enabling offline access and efficient querying of synced data.

Main components:
    - Database: Async database connection and query manager
    - schema: SQL DDL definitions for all tables

Example:
    from whoop_sync.localdb import Database

    async with Database("health.db") as db:
        await db.initialize()
        users = await db.fetch_all("SELECT * FROM users")
"""

from whoop_sync.localdb.database import (
    Database,
    DatabaseConnectionError,
    DatabaseError,
    DatabaseQueryError,
)
from whoop_sync.localdb.schema import (
    ALL_METRIC_TYPES,
    ALL_SCHEMA_SQL,
    METRIC_TYPE_BODY_MEASUREMENT,
    METRIC_TYPE_CYCLE,
    METRIC_TYPE_RECOVERY,
    METRIC_TYPE_SLEEP,
    METRIC_TYPE_USER,
    METRIC_TYPE_WORKOUT,
    SCHEMA_INDEXES,
    SCHEMA_TABLES,
    TABLE_BODY_MEASUREMENTS,
    TABLE_CYCLES,
    TABLE_RECOVERIES,
    TABLE_SLEEPS,
    TABLE_SYNC_STATUS,
    TABLE_USERS,
    TABLE_WORKOUTS,
)

__all__ = [
    # Database classes
    "Database",
    "DatabaseError",
    "DatabaseConnectionError",
    "DatabaseQueryError",
    # Table names
    "TABLE_USERS",
    "TABLE_BODY_MEASUREMENTS",
    "TABLE_CYCLES",
    "TABLE_RECOVERIES",
    "TABLE_SLEEPS",
    "TABLE_WORKOUTS",
    "TABLE_SYNC_STATUS",
    # Schema lists
    "SCHEMA_TABLES",
    "SCHEMA_INDEXES",
    "ALL_SCHEMA_SQL",
    # Metric types
    "METRIC_TYPE_USER",
    "METRIC_TYPE_BODY_MEASUREMENT",
    "METRIC_TYPE_CYCLE",
    "METRIC_TYPE_RECOVERY",
    "METRIC_TYPE_SLEEP",
    "METRIC_TYPE_WORKOUT",
    "ALL_METRIC_TYPES",
]
