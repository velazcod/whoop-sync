"""SQLite database schema definitions for WHOOP data storage.

This module contains all SQL DDL statements for creating and managing
the database schema. Tables are designed to store WHOOP health data
with proper normalization and indexing for efficient queries.

Tables:
    - users: User profile information
    - body_measurements: User body measurements (height, weight, max HR)
    - cycles: Physiological cycles (day strain periods)
    - recoveries: Recovery scores tied to cycles
    - sleeps: Sleep activities with detailed stage data
    - workouts: Workout activities with HR zone data
    - sync_status: Tracks last sync time per metric type
"""

from __future__ import annotations

# =============================================================================
# Table Names
# =============================================================================

TABLE_USERS = "users"
TABLE_BODY_MEASUREMENTS = "body_measurements"
TABLE_CYCLES = "cycles"
TABLE_RECOVERIES = "recoveries"
TABLE_SLEEPS = "sleeps"
TABLE_WORKOUTS = "workouts"
TABLE_SYNC_STATUS = "sync_status"

# =============================================================================
# Users Table
# =============================================================================

CREATE_USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    email TEXT NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# =============================================================================
# Body Measurements Table
# =============================================================================

CREATE_BODY_MEASUREMENTS_TABLE = """
CREATE TABLE IF NOT EXISTS body_measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    height_meter REAL NOT NULL,
    weight_kilogram REAL NOT NULL,
    max_heart_rate INTEGER NOT NULL,
    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

CREATE_BODY_MEASUREMENTS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_body_measurements_user 
ON body_measurements(user_id);
"""

# =============================================================================
# Cycles Table
# =============================================================================

CREATE_CYCLES_TABLE = """
CREATE TABLE IF NOT EXISTS cycles (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    start TIMESTAMP NOT NULL,
    end TIMESTAMP,
    timezone_offset TEXT NOT NULL,
    score_state TEXT NOT NULL,
    -- CycleScore fields (nullable when score_state != SCORED)
    strain REAL,
    kilojoule REAL,
    average_heart_rate INTEGER,
    max_heart_rate INTEGER,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

CREATE_CYCLES_USER_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_cycles_user_start 
ON cycles(user_id, start);
"""

CREATE_CYCLES_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_cycles_start 
ON cycles(start);
"""

# =============================================================================
# Recoveries Table
# =============================================================================

CREATE_RECOVERIES_TABLE = """
CREATE TABLE IF NOT EXISTS recoveries (
    cycle_id INTEGER PRIMARY KEY,
    sleep_id TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    score_state TEXT NOT NULL,
    -- RecoveryScore fields (nullable when score_state != SCORED)
    user_calibrating INTEGER,
    recovery_score INTEGER,
    resting_heart_rate INTEGER,
    hrv_rmssd_milli REAL,
    spo2_percentage REAL,
    skin_temp_celsius REAL,
    FOREIGN KEY (cycle_id) REFERENCES cycles(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

CREATE_RECOVERIES_USER_INDEX = """
CREATE INDEX IF NOT EXISTS idx_recoveries_user 
ON recoveries(user_id);
"""

CREATE_RECOVERIES_SLEEP_INDEX = """
CREATE INDEX IF NOT EXISTS idx_recoveries_sleep 
ON recoveries(sleep_id);
"""

# =============================================================================
# Sleeps Table
# =============================================================================

CREATE_SLEEPS_TABLE = """
CREATE TABLE IF NOT EXISTS sleeps (
    id TEXT PRIMARY KEY,
    cycle_id INTEGER NOT NULL,
    v1_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    start TIMESTAMP NOT NULL,
    end TIMESTAMP NOT NULL,
    timezone_offset TEXT NOT NULL,
    nap INTEGER NOT NULL,
    score_state TEXT NOT NULL,
    -- SleepScore fields (nullable when score_state != SCORED)
    respiratory_rate REAL,
    sleep_performance_percentage REAL,
    sleep_consistency_percentage REAL,
    sleep_efficiency_percentage REAL,
    -- SleepStageSummary fields
    total_in_bed_time_milli INTEGER,
    total_awake_time_milli INTEGER,
    total_no_data_time_milli INTEGER,
    total_light_sleep_time_milli INTEGER,
    total_slow_wave_sleep_time_milli INTEGER,
    total_rem_sleep_time_milli INTEGER,
    sleep_cycle_count INTEGER,
    disturbance_count INTEGER,
    -- SleepNeeded fields
    baseline_milli INTEGER,
    need_from_sleep_debt_milli INTEGER,
    need_from_recent_strain_milli INTEGER,
    need_from_recent_nap_milli INTEGER,
    FOREIGN KEY (cycle_id) REFERENCES cycles(id) ON DELETE CASCADE,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

CREATE_SLEEPS_USER_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_sleeps_user_start 
ON sleeps(user_id, start);
"""

CREATE_SLEEPS_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_sleeps_start 
ON sleeps(start);
"""

CREATE_SLEEPS_CYCLE_INDEX = """
CREATE INDEX IF NOT EXISTS idx_sleeps_cycle 
ON sleeps(cycle_id);
"""

# =============================================================================
# Workouts Table
# =============================================================================

CREATE_WORKOUTS_TABLE = """
CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,
    v1_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    start TIMESTAMP NOT NULL,
    end TIMESTAMP NOT NULL,
    timezone_offset TEXT NOT NULL,
    sport_id INTEGER NOT NULL,
    sport_name TEXT NOT NULL,
    score_state TEXT NOT NULL,
    -- WorkoutScore fields (nullable when score_state != SCORED)
    strain REAL,
    average_heart_rate INTEGER,
    max_heart_rate INTEGER,
    kilojoule REAL,
    percent_recorded REAL,
    distance_meter REAL,
    altitude_gain_meter REAL,
    altitude_change_meter REAL,
    -- ZoneDurations fields
    zone_zero_milli INTEGER,
    zone_one_milli INTEGER,
    zone_two_milli INTEGER,
    zone_three_milli INTEGER,
    zone_four_milli INTEGER,
    zone_five_milli INTEGER,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);
"""

CREATE_WORKOUTS_USER_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_workouts_user_start 
ON workouts(user_id, start);
"""

CREATE_WORKOUTS_START_INDEX = """
CREATE INDEX IF NOT EXISTS idx_workouts_start 
ON workouts(start);
"""

CREATE_WORKOUTS_SPORT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_workouts_sport 
ON workouts(sport_id);
"""

# =============================================================================
# Sync Status Table
# =============================================================================

CREATE_SYNC_STATUS_TABLE = """
CREATE TABLE IF NOT EXISTS sync_status (
    metric_type TEXT PRIMARY KEY,
    last_sync_at TIMESTAMP NOT NULL,
    last_record_updated_at TIMESTAMP,
    records_synced INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# =============================================================================
# All Schema Definitions
# =============================================================================

# Order matters for foreign key constraints
SCHEMA_TABLES = [
    CREATE_USERS_TABLE,
    CREATE_BODY_MEASUREMENTS_TABLE,
    CREATE_CYCLES_TABLE,
    CREATE_RECOVERIES_TABLE,
    CREATE_SLEEPS_TABLE,
    CREATE_WORKOUTS_TABLE,
    CREATE_SYNC_STATUS_TABLE,
]

SCHEMA_INDEXES = [
    CREATE_BODY_MEASUREMENTS_INDEX,
    CREATE_CYCLES_USER_START_INDEX,
    CREATE_CYCLES_START_INDEX,
    CREATE_RECOVERIES_USER_INDEX,
    CREATE_RECOVERIES_SLEEP_INDEX,
    CREATE_SLEEPS_USER_START_INDEX,
    CREATE_SLEEPS_START_INDEX,
    CREATE_SLEEPS_CYCLE_INDEX,
    CREATE_WORKOUTS_USER_START_INDEX,
    CREATE_WORKOUTS_START_INDEX,
    CREATE_WORKOUTS_SPORT_INDEX,
]

# Combined list for full schema creation
ALL_SCHEMA_SQL = SCHEMA_TABLES + SCHEMA_INDEXES

# =============================================================================
# Metric Types for Sync Status
# =============================================================================

METRIC_TYPE_USER = "user"
METRIC_TYPE_BODY_MEASUREMENT = "body_measurement"
METRIC_TYPE_CYCLE = "cycle"
METRIC_TYPE_RECOVERY = "recovery"
METRIC_TYPE_SLEEP = "sleep"
METRIC_TYPE_WORKOUT = "workout"

ALL_METRIC_TYPES = [
    METRIC_TYPE_USER,
    METRIC_TYPE_BODY_MEASUREMENT,
    METRIC_TYPE_CYCLE,
    METRIC_TYPE_RECOVERY,
    METRIC_TYPE_SLEEP,
    METRIC_TYPE_WORKOUT,
]

# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Table names
    "TABLE_USERS",
    "TABLE_BODY_MEASUREMENTS",
    "TABLE_CYCLES",
    "TABLE_RECOVERIES",
    "TABLE_SLEEPS",
    "TABLE_WORKOUTS",
    "TABLE_SYNC_STATUS",
    # Schema SQL
    "SCHEMA_TABLES",
    "SCHEMA_INDEXES",
    "ALL_SCHEMA_SQL",
    # Individual table DDL
    "CREATE_USERS_TABLE",
    "CREATE_BODY_MEASUREMENTS_TABLE",
    "CREATE_CYCLES_TABLE",
    "CREATE_RECOVERIES_TABLE",
    "CREATE_SLEEPS_TABLE",
    "CREATE_WORKOUTS_TABLE",
    "CREATE_SYNC_STATUS_TABLE",
    # Metric types
    "METRIC_TYPE_USER",
    "METRIC_TYPE_BODY_MEASUREMENT",
    "METRIC_TYPE_CYCLE",
    "METRIC_TYPE_RECOVERY",
    "METRIC_TYPE_SLEEP",
    "METRIC_TYPE_WORKOUT",
    "ALL_METRIC_TYPES",
]
