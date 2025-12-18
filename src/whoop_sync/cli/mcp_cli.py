#!/usr/bin/env python3
"""Command-line interface for the Whoop MCP server.

This module provides the 'whoop-mcp' command with subcommands for
starting the MCP server, checking database status, and generating
configuration for Claude Desktop.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
from pathlib import Path

import click

from whoop_sync.core.config import get_config
from whoop_sync.localdb.database import Database
from whoop_sync.mcp.server import WhoopMCPServer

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


@click.group()
@click.option(
    "--profile-path",
    type=click.Path(file_okay=False, dir_okay=True, path_type=Path),
    help="Path to profile directory containing config and data.",
)
@click.pass_context
def main(ctx: click.Context, profile_path: Path | None) -> None:
    """WHOOP MCP Server CLI.

    Manage the Model Context Protocol (MCP) server for WHOOP health data.
    """
    ctx.ensure_object(dict)
    ctx.obj["profile_path"] = profile_path


@main.command()
@click.pass_context
def server(ctx: click.Context) -> None:
    """Start the MCP server using stdio transport.

    This command blocks and communicates via stdin/stdout.
    It is intended to be run by an MCP client (like Claude Desktop).
    """
    profile_path = ctx.obj["profile_path"]

    async def _server_async() -> None:
        try:
            config = get_config(profile_path=profile_path)

            # Ensure database exists before starting server

            if not config.database_path.exists():
                # We log to stderr because stdout is used for MCP protocol
                click.secho(
                    f"Error: Database not found at {config.database_path}.\n"
                    "Please run 'whoop-sync sync' first to populate data.",
                    fg="red",
                    err=True
                )
                sys.exit(1)

            mcp_server = WhoopMCPServer(config.database_path)
            await mcp_server.run()

        except Exception as e:
            # Log to stderr to avoid breaking MCP protocol
            click.secho(f"Server Error: {e}", fg="red", err=True)
            logger.exception("MCP Server failed")
            sys.exit(1)

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(_server_async())


@main.command()
@click.pass_context
def info(ctx: click.Context) -> None:
    """Display database statistics and sync status."""
    profile_path = ctx.obj["profile_path"]

    async def _info_async() -> None:
        try:
            config = get_config(profile_path=profile_path)
            db_path = config.database_path

            click.secho("WHOOP MCP Server Info", bold=True)
            click.secho("=====================", bold=True)
            click.echo(f"Profile Path: {config.profile_path}")
            click.echo(f"Database Path: {db_path}")

            if not db_path.exists():
                click.secho("\nDatabase file not found.", fg="yellow")
                click.echo("Run 'whoop-sync sync' to create and populate the database.")
                return

            # Calculate file size
            size_bytes = db_path.stat().st_size
            if size_bytes < 1024:
                size_str = f"{size_bytes} B"
            elif size_bytes < 1024 * 1024:
                size_str = f"{size_bytes / 1024:.1f} KB"
            else:
                size_str = f"{size_bytes / (1024 * 1024):.1f} MB"

            click.echo(f"Database Size: {size_str}")

            async with Database(db_path) as db:
                await db.connect()

                # Check tables
                tables = ["users", "cycles", "recoveries", "sleeps", "workouts"]
                click.secho("\nTable Statistics:", bold=True)

                for table in tables:

                    if await db.table_exists(table):
                        count = await db.fetch_value(f"SELECT COUNT(*) FROM {table}")
                        click.echo(f"  {table:<15} {count} records")
                    else:
                        click.echo(f"  {table:<15} 0 records (table missing)")

                # Check sync status
                if await db.table_exists("sync_status"):
                    status_rows = await db.fetch_all("SELECT * FROM sync_status")

                    click.secho("\nLast Sync:", bold=True)
                    if not status_rows:
                        click.echo("  No sync history recorded.")
                    else:
                        for row in status_rows:
                            metric = row["metric_type"]
                            last_sync = row["last_sync_at"]

                            # Simplify timestamp display
                            if last_sync and "T" in str(last_sync):
                                last_sync = str(last_sync).replace("T", " ").split(".")[0]

                            click.echo(f"  {metric:<10} {last_sync}")
                else:
                    click.echo("\nSync status table missing.")

        except Exception as e:
            _handle_async_error(e)

    asyncio.run(_info_async())


@main.command()
@click.pass_context
def config(ctx: click.Context) -> None:
    """Print configuration for Claude Desktop."""
    profile_path = ctx.obj["profile_path"]

    args = ["server"]

    if profile_path:
        args = ["--profile-path", str(profile_path), "server"]

    config_data = {
        "mcpServers": {
            "whoop-health": {
                "command": "whoop-mcp",
                "args": args
            }
        }
    }

    print(json.dumps(config_data, indent=2))


if __name__ == "__main__":
    main()
