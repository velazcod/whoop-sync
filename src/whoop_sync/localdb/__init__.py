"""LocalDB module for SQLite storage and sync.

This module provides local SQLite database storage for WHOOP health data,
enabling offline access and efficient querying of synced data.

Main components:
    - Database: Async database connection and query manager
    - SyncManager: Orchestrates data sync from API to DB
    - schema: SQL DDL definitions for all tables

Example:
    from whoop_sync.localdb import Database, SyncManager
    from whoop_sync.core.client import WhoopSyncClient

    async with Database("health.db") as db, WhoopSyncClient() as client:
        await db.initialize()
        manager = SyncManager(client, db)
        await manager.sync_recent(days=7)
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
from whoop_sync.localdb.sync import MetricType, SyncManager

__all__ = [
    # Database classes
    "Database",
    "DatabaseError",
    "DatabaseConnectionError",
    "DatabaseQueryError",
    # Sync classes
    "SyncManager",
    "MetricType",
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
