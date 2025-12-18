#!/usr/bin/env python3
"""Command-line interface for whoop-sync.

This module provides the 'whoop-sync' command with subcommands for
authentication, data synchronization, status checking, and data export.
"""

from __future__ import annotations

import asyncio
import csv
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import click

from whoop_sync.core.auth import AuthManager
from whoop_sync.core.client import WhoopSyncClient
from whoop_sync.core.config import get_config
from whoop_sync.localdb.database import Database
from whoop_sync.localdb.sync import MetricType, SyncManager

# Configure logging
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


def _handle_async_error(e: Exception) -> None:
    """Handle exceptions from async functions."""
    click.secho(f"Error: {e}", fg="red", err=True)
    logger.debug("Exception details:", exc_info=e)
    sys.exit(1)


def _get_loop() -> asyncio.AbstractEventLoop:
    """Get or create the event loop."""
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop


@click.group()
@click.option(
    "--profile-path",
    type=click.Path(file_okay=False, dir_okay=True, path_type=Path),
    help="Path to profile directory containing config and data.",
)
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose logging.")
@click.pass_context
def main(ctx: click.Context, profile_path: Path | None, verbose: bool) -> None:
    """WHOOP data synchronization tool.

    Syncs your WHOOP health data to a local SQLite database.
    """
    ctx.ensure_object(dict)
    ctx.obj["profile_path"] = profile_path

    if verbose:
        logging.getLogger("whoop_sync").setLevel(logging.INFO)


@main.command()
@click.option("--client-id", help="WHOOP OAuth Client ID.")
@click.option("--client-secret", help="WHOOP OAuth Client Secret.")
@click.pass_context
def login(ctx: click.Context, client_id: str | None, client_secret: str | None) -> None:
    """Authenticate with WHOOP.

    Opens a browser window to log in to your WHOOP account and authorize
    the application. Stores the access token locally.
    """
    profile_path = ctx.obj["profile_path"]

    async def _login_async() -> None:
        try:
            # Load config, updating with provided credentials if any
            config = get_config(
                profile_path=profile_path,
                client_id=client_id,
                client_secret=client_secret
            )

            # Save credentials if provided
            if client_id or client_secret:
                config.save()
                click.echo(f"Configuration saved to {config.config_file}")

            if not config.is_configured():
                click.secho(
                    "Error: Client ID and Secret are required. "
                    "Provide them via options or environment variables.",
                    fg="red"
                )
                sys.exit(1)

            auth_manager = AuthManager(config)

            click.echo("Starting authentication flow...")
            await auth_manager.authenticate()

            click.secho("Successfully authenticated!", fg="green")

        except Exception as e:
            _handle_async_error(e)

    asyncio.run(_login_async())


@main.command()
@click.option(
    "--last-days",
    type=int,
    default=7,
    help="Sync data for the last N days (default: 7)."
)
@click.option(
    "--start-date",
    help="Start date (YYYY-MM-DD). Overrides --last-days."
)
@click.option(
    "--end-date",
    help="End date (YYYY-MM-DD). Defaults to today."
)
@click.option(
    "--metrics",
    help="Comma-separated list of metrics to sync (e.g., 'sleep,recovery')."
)
@click.pass_context
def sync(
    ctx: click.Context,
    last_days: int,
    start_date: str | None,
    end_date: str | None,
    metrics: str | None
) -> None:
    """Synchronize data from WHOOP API.

    Fetches data from WHOOP and updates the local database.
    By default, syncs the last 7 days of data.
    """
    profile_path = ctx.obj["profile_path"]

    async def _sync_async() -> None:
        try:
            config = get_config(profile_path=profile_path)

            if not config.has_token():
                click.secho("Not authenticated. Please run 'whoop-sync login' first.", fg="yellow")
                sys.exit(1)

            # Determine date range
            start_dt: datetime | None = None
            end_dt: datetime | None = None

            if start_date:
                try:
                    start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                except ValueError:
                    click.secho("Error: Invalid start date format. Use YYYY-MM-DD.", fg="red")
                    sys.exit(1)

                if end_date:
                    try:
                        end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                    except ValueError:
                        click.secho("Error: Invalid end date format. Use YYYY-MM-DD.", fg="red")
                        sys.exit(1)

            # Determine metrics to sync
            metrics_to_sync: list[str] | None = None
            if metrics:
                try:
                    metrics_to_sync = [m.strip() for m in metrics.split(",")]
                    # Validate metrics
                    valid_metrics = {m.value for m in MetricType}
                    for m in metrics_to_sync:
                        if m not in valid_metrics:
                            click.secho(
                                f"Warning: Invalid metric '{m}'. Valid options: {', '.join(sorted(valid_metrics))}",
                                fg="yellow"
                            )
                except Exception as e:
                    click.secho(f"Error parsing metrics: {e}", fg="red")
                    sys.exit(1)

            async with WhoopSyncClient(config) as client, Database(config.database_path) as db:
                await db.initialize()
                sync_manager = SyncManager(client, db)

                click.echo("Syncing data...")

                results = {}
                if metrics_to_sync:
                    for metric in metrics_to_sync:
                        count = await sync_manager.sync_metric(metric, start=start_dt, end=end_dt)
                        results[metric] = count
                elif start_dt:
                    results = await sync_manager.sync_all(start=start_dt, end=end_dt)
                else:
                    results = await sync_manager.sync_recent(days=last_days)

                click.echo("\nSync results:")
                for metric, count in results.items():
                    click.echo(f"  {metric}: {count} records")

                click.secho("\nSync completed successfully!", fg="green")

        except Exception as e:
            _handle_async_error(e)

    asyncio.run(_sync_async())


@main.command()
@click.pass_context
def status(ctx: click.Context) -> None:
    """Show current sync status.

    Displays database path, profile information, and last sync times
    for each metric type.
    """
    profile_path = ctx.obj["profile_path"]

    async def _status_async() -> None:
        try:
            config = get_config(profile_path=profile_path)

            click.secho("Configuration:", bold=True)
            click.echo(f"  Profile Path: {config.profile_path}")
            click.echo(f"  Database Path: {config.database_path}")
            click.echo(f"  Configured: {'Yes' if config.is_configured() else 'No'}")
            click.echo(f"  Authenticated: {'Yes' if config.has_token() else 'No'}")

            if not config.database_path.exists():
                click.echo("\nDatabase does not exist yet.")
                return

            async with Database(config.database_path) as db:
                await db.connect()
                # Check if tables exist first to avoid errors on fresh db
                if not await db.table_exists("sync_status"):
                    click.echo("\nDatabase initialized but empty.")
                    return

                sync_status = await db.get_all_sync_status()

                click.secho("\nSync Status:", bold=True)
                if not sync_status:
                    click.echo("  No sync history found.")
                else:
                    # Sort by metric type for consistent output
                    for metric in sorted(sync_status.keys()):
                        status = sync_status[metric]
                        last_sync = status.get("last_sync_at", "Never")
                        records = status.get("records_synced", 0)

                        # Format date if it's a string
                        if isinstance(last_sync, str):
                            try:
                                dt = datetime.fromisoformat(last_sync)
                                last_sync = dt.strftime("%Y-%m-%d %H:%M:%S")
                            except ValueError:
                                pass

                        click.echo(f"  {metric:<20} Last Sync: {last_sync:<25} Total Synced: {records}")

            # Get record counts
            click.secho("\nRecord Counts:", bold=True)
            async with Database(config.database_path) as db:
                await db.connect()
                tables = ["cycles", "recoveries", "sleeps", "workouts", "body_measurements"]
                for table in tables:
                    if await db.table_exists(table):
                        count = await db.fetch_value(f"SELECT COUNT(*) FROM {table}")
                        click.echo(f"  {table:<20} {count}")
                    else:
                        click.echo(f"  {table:<20} 0 (table not created)")

        except Exception as e:
            _handle_async_error(e)

    asyncio.run(_status_async())


@main.command()
@click.argument("table_name")
@click.option(
    "--format",
    type=click.Choice(["csv", "json"], case_sensitive=False),
    default="csv",
    help="Output format (default: csv)."
)
@click.option(
    "--output",
    type=click.Path(writable=True, path_type=Path),
    help="Output file path. Defaults to {table_name}.{format}"
)
@click.pass_context
def export(
    ctx: click.Context,
    table_name: str,
    format: str,
    output: Path | None
) -> None:
    """Export data to a file.

    TABLE_NAME must be one of: cycles, recoveries, sleeps, workouts, body_measurements.
    """
    profile_path = ctx.obj["profile_path"]

    valid_tables = ["cycles", "recoveries", "sleeps", "workouts", "body_measurements", "users"]
    if table_name not in valid_tables:
        click.secho(
            f"Error: Invalid table name '{table_name}'. "
            f"Valid options: {', '.join(valid_tables)}",
            fg="red"
        )
        sys.exit(1)

    # Set default output filename if not provided
    if output is None:
        output = Path(f"{table_name}.{format}")

    async def _export_async() -> None:
        try:
            config = get_config(profile_path=profile_path)

            if not config.database_path.exists():
                click.secho("Error: Database not found. Run 'whoop-sync sync' first.", fg="red")
                sys.exit(1)

            async with Database(config.database_path) as db:
                await db.connect()

                if not await db.table_exists(table_name):
                    click.secho(f"Error: Table '{table_name}' does not exist.", fg="red")
                    sys.exit(1)

                click.echo(f"Fetching data from {table_name}...")
                rows = await db.fetch_all(f"SELECT * FROM {table_name}")

                if not rows:
                    click.secho(f"No data found in table '{table_name}'.", fg="yellow")
                    return

                click.echo(f"Exporting {len(rows)} records to {output}...")

                if format == "csv":
                    with open(output, "w", newline="", encoding="utf-8") as f:
                        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
                        writer.writeheader()
                        writer.writerows(rows)
                elif format == "json":
                    with open(output, "w", encoding="utf-8") as f:
                        # Use default=str to handle datetime objects
                        json.dump(rows, f, indent=2, default=str)

                click.secho("Export completed successfully!", fg="green")

        except Exception as e:
            _handle_async_error(e)

    asyncio.run(_export_async())


if __name__ == "__main__":
    main()
