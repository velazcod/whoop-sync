"""MCP tool definitions for analyzing WHOOP data.

This module contains the implementation of tools exposed to AI assistants
via the MCP server. Each tool accepts a Database connection and tool-specific
arguments, returning formatted text results.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, TypedDict

from whoop_sync.localdb.database import Database

if TYPE_CHECKING:
    from whoop_sync.mcp.server import WhoopMCPServer

logger = logging.getLogger(__name__)


def get_date_range(
    start_date: str | None, end_date: str | None, days: int = 7
) -> tuple[str, str]:
    """Calculate start and end dates for queries.

    Args:
        start_date: Optional start date string (ISO format).
        end_date: Optional end date string (ISO format).
        days: Number of days to look back if start_date is not provided.

    Returns:
        Tuple of (start_iso, end_iso) strings.
    """
    end = datetime.fromisoformat(end_date) if end_date else datetime.now(timezone.utc)

    if start_date:
        start = datetime.fromisoformat(start_date)
    else:
        start = end - timedelta(days=days)

    return start.isoformat(), end.isoformat()


async def query_health_data(db: Database, query: str) -> str:
    """Execute a read-only SQL query.

    Args:
        db: Database connection.
        query: SQL SELECT query to execute.

    Returns:
        Formatted query results as text.
    """
    query = query.strip()
    if not query.upper().startswith("SELECT"):
        return "Error: Only SELECT queries are allowed."

    try:
        rows = await db.fetch_all(query)
        if not rows:
            return "No results found."

        # Format results nicely
        # Get column names from first row
        columns = list(rows[0].keys())

        lines = []
        lines.append(f"Found {len(rows)} rows:")
        lines.append(", ".join(columns))
        lines.append("-" * 40)

        for row in rows:
            values = [str(row[col]) for col in columns]
            lines.append(", ".join(values))

        return "\n".join(lines)
    except Exception as e:
        return f"Query error: {e}"


async def get_recovery_summary(
    db: Database,
    start_date: str | None = None,
    end_date: str | None = None,
    days: int = 7,
) -> str:
    """Aggregate recovery data.

    Args:
        db: Database connection.
        start_date: Optional start date (ISO format).
        end_date: Optional end date (ISO format).
        days: Days to look back (default 7).

    Returns:
        Formatted recovery summary.
    """
    start, end = get_date_range(start_date, end_date, days)

    query = """
        SELECT
            AVG(r.recovery_score) as avg_recovery,
            MIN(r.recovery_score) as min_recovery,
            MAX(r.recovery_score) as max_recovery,
            AVG(r.hrv_rmssd_milli) as avg_hrv,
            AVG(r.resting_heart_rate) as avg_rhr,
            COUNT(*) as count
        FROM recoveries r
        JOIN cycles c ON r.cycle_id = c.id
        WHERE c.start >= ? AND c.start <= ?
        AND r.score_state = 'SCORED'
    """

    result = await db.fetch_one(query, (start, end))

    if not result or result["count"] == 0:
        return f"No recovery data found between {start} and {end}."

    avg_rec = round(result["avg_recovery"] or 0, 1)
    min_rec = result["min_recovery"]
    max_rec = result["max_recovery"]
    avg_hrv = round(result["avg_hrv"] or 0, 1)
    avg_rhr = round(result["avg_rhr"] or 0, 1)
    count = result["count"]

    return (
        f"Recovery Summary ({count} days)\n"
        f"Period: {start[:10]} to {end[:10]}\n"
        f"----------------------------------------\n"
        f"Recovery Score: {avg_rec}% (Range: {min_rec}-{max_rec})\n"
        f"Average HRV:    {avg_hrv} ms\n"
        f"Average RHR:    {avg_rhr} bpm"
    )


async def get_sleep_analysis(
    db: Database,
    start_date: str | None = None,
    end_date: str | None = None,
    days: int = 7,
) -> str:
    """Analyze sleep patterns.

    Args:
        db: Database connection.
        start_date: Optional start date (ISO format).
        end_date: Optional end date (ISO format).
        days: Days to look back (default 7).

    Returns:
        Formatted sleep analysis.
    """
    start, end = get_date_range(start_date, end_date, days)

    query = """
        SELECT
            AVG(total_in_bed_time_milli) as avg_duration,
            AVG(sleep_efficiency_percentage) as avg_efficiency,
            AVG(sleep_performance_percentage) as avg_performance,
            AVG(total_rem_sleep_time_milli) as avg_rem,
            AVG(total_slow_wave_sleep_time_milli) as avg_sws,
            AVG(total_light_sleep_time_milli) as avg_light,
            COUNT(*) as count
        FROM sleeps
        WHERE start >= ? AND start <= ?
        AND score_state = 'SCORED'
    """

    result = await db.fetch_one(query, (start, end))

    if not result or result["count"] == 0:
        return f"No sleep data found between {start} and {end}."

    def ms_to_hours(ms: float | None) -> float:
        return round((ms or 0) / (1000 * 60 * 60), 2)

    avg_dur = ms_to_hours(result["avg_duration"])
    avg_eff = round(result["avg_efficiency"] or 0, 1)
    avg_perf = round(result["avg_performance"] or 0, 1)
    avg_rem = ms_to_hours(result["avg_rem"])
    avg_sws = ms_to_hours(result["avg_sws"])
    avg_light = ms_to_hours(result["avg_light"])
    count = result["count"]

    return (
        f"Sleep Analysis ({count} nights)\n"
        f"Period: {start[:10]} to {end[:10]}\n"
        f"----------------------------------------\n"
        f"Avg Duration:    {avg_dur} hrs\n"
        f"Avg Efficiency:  {avg_eff}%\n"
        f"Avg Performance: {avg_perf}%\n"
        f"\nStage Breakdown:\n"
        f"  REM:   {avg_rem} hrs\n"
        f"  SWS:   {avg_sws} hrs\n"
        f"  Light: {avg_light} hrs"
    )


async def get_workout_summary(
    db: Database,
    start_date: str | None = None,
    end_date: str | None = None,
    sport_name: str | None = None,
) -> str:
    """Summarize workouts.

    Args:
        db: Database connection.
        start_date: Optional start date (ISO format).
        end_date: Optional end date (ISO format).
        sport_name: Optional sport name filter.

    Returns:
        Formatted workout summary.
    """
    start, end = get_date_range(start_date, end_date, 30)  # Default 30 days for workouts

    base_query = """
        SELECT
            sport_name,
            COUNT(*) as count,
            SUM(strain) as total_strain,
            AVG(strain) as avg_strain,
            SUM(kilojoule) as total_kj,
            AVG(average_heart_rate) as avg_hr,
            MAX(max_heart_rate) as max_hr_peak
        FROM workouts
        WHERE start >= ? AND start <= ?
        AND score_state = 'SCORED'
    """
    params = [start, end]

    if sport_name:
        base_query += " AND sport_name LIKE ?"
        params.append(f"%{sport_name}%")

    base_query += " GROUP BY sport_name ORDER BY count DESC"

    rows = await db.fetch_all(base_query, tuple(params))

    if not rows:
        return f"No workouts found between {start} and {end}."

    lines = [
        "Workout Summary",
        f"Period: {start[:10]} to {end[:10]}",
        "----------------------------------------"
    ]

    total_count = sum(r["count"] for r in rows)
    lines.append(f"Total Workouts: {total_count}\n")

    for row in rows:
        sport = row["sport_name"]
        count = row["count"]
        avg_strain = round(row["avg_strain"] or 0, 1)
        total_kj = int(row["total_kj"] or 0)
        avg_hr = int(row["avg_hr"] or 0)

        lines.append(f"{sport}:")
        lines.append(f"  Count: {count}")
        lines.append(f"  Avg Strain: {avg_strain}")
        lines.append(f"  Total KJ: {total_kj}")
        lines.append(f"  Avg HR: {avg_hr} bpm")
        lines.append("")

    return "\n".join(lines)


async def get_strain_trends(
    db: Database,
    days: int = 14,
) -> str:
    """Get daily strain trends.

    Args:
        db: Database connection.
        days: Days to look back (default 14).

    Returns:
        Formatted strain trends.
    """
    start, end = get_date_range(None, None, days)

    query = """
        SELECT start, strain, score_state
        FROM cycles
        WHERE start >= ? AND start <= ?
        ORDER BY start ASC
    """

    rows = await db.fetch_all(query, (start, end))

    if not rows:
        return f"No strain data found for last {days} days."

    lines = [
        f"Strain Trends (Last {days} days)",
        "----------------------------------------"
    ]

    for row in rows:
        date_str = row["start"][:10]
        strain = round(row["strain"] or 0, 1)
        state = row["score_state"]

        strain_display = f"{strain} ({state})" if state != "SCORED" else str(strain)

        lines.append(f"{date_str}: {strain_display}")

    return "\n".join(lines)


async def get_hrv_trends(
    db: Database,
    days: int = 14,
) -> str:
    """Get HRV trends over time.

    Args:
        db: Database connection.
        days: Days to look back (default 14).

    Returns:
        Formatted HRV trends.
    """
    start, end = get_date_range(None, None, days)

    query = """
        SELECT c.start, r.hrv_rmssd_milli
        FROM recoveries r
        JOIN cycles c ON r.cycle_id = c.id
        WHERE c.start >= ? AND c.start <= ?
        AND r.score_state = 'SCORED'
        ORDER BY c.start ASC
    """

    rows = await db.fetch_all(query, (start, end))

    if not rows:
        return f"No HRV data found for last {days} days."

    lines = [
        f"HRV Trends (Last {days} days)",
        "----------------------------------------"
    ]

    for row in rows:
        date_str = row["start"][:10]
        hrv = round(row["hrv_rmssd_milli"] or 0, 1)
        lines.append(f"{date_str}: {hrv} ms")

    return "\n".join(lines)


async def get_database_schema(db: Database) -> str:
    """Get full schema information.

    Args:
        db: Database connection.

    Returns:
        Formatted schema description.
    """
    tables = await db.fetch_all(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )

    if not tables:
        return "Database is empty."

    lines = ["Database Schema", "=================="]

    for table in tables:
        name = table["name"]
        lines.append(f"\nTable: {name}")
        lines.append("-" * (len(name) + 7))

        columns = await db.get_table_info(name)
        for col in columns:
            pk = " (PK)" if col["pk"] else ""
            notnull = " NOT NULL" if col["notnull"] else ""
            lines.append(f"  {col['name']}: {col['type']}{notnull}{pk}")

    return "\n".join(lines)


class ToolDefinition(TypedDict):
    """Type definition for tool registration."""

    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[..., Awaitable[Any]]


# Tool definitions
TOOLS: list[ToolDefinition] = [
    {
        "name": "query_health_data",
        "description": "Execute a read-only SQL SELECT query on the health database.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "SQL SELECT query to execute"}
            },
            "required": ["query"]
        },
        "handler": query_health_data
    },
    {
        "name": "get_recovery_summary",
        "description": "Get recovery metrics summary (Recovery Score, HRV, RHR).",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                "days": {"type": "integer", "description": "Number of days to analyze (default 7)"}
            }
        },
        "handler": get_recovery_summary
    },
    {
        "name": "get_sleep_analysis",
        "description": "Analyze sleep patterns (Duration, Efficiency, Stages).",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                "days": {"type": "integer", "description": "Number of days to analyze (default 7)"}
            }
        },
        "handler": get_sleep_analysis
    },
    {
        "name": "get_workout_summary",
        "description": "Summarize workouts by sport type.",
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {"type": "string", "description": "Start date (YYYY-MM-DD)"},
                "end_date": {"type": "string", "description": "End date (YYYY-MM-DD)"},
                "sport_name": {"type": "string", "description": "Filter by sport name (partial match)"}
            }
        },
        "handler": get_workout_summary
    },
    {
        "name": "get_strain_trends",
        "description": "Get daily strain trends.",
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Number of days (default 14)"}
            }
        },
        "handler": get_strain_trends
    },
    {
        "name": "get_hrv_trends",
        "description": "Get daily HRV trends.",
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Number of days (default 14)"}
            }
        },
        "handler": get_hrv_trends
    },
    {
        "name": "get_database_schema",
        "description": "Get detailed database schema information.",
        "input_schema": {
            "type": "object",
            "properties": {}
        },
        "handler": get_database_schema
    }
]


def register_all_tools(server: WhoopMCPServer) -> None:
    """Register all tools with the MCP server.

    Args:
        server: The WhoopMCPServer instance.
    """
    for tool in TOOLS:
        server.register_tool(
            name=tool["name"],
            description=tool["description"],
            input_schema=tool["input_schema"],
            handler=tool["handler"]
        )
