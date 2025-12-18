"""MCP Server implementation for Whoop Sync.

This module provides the WhoopMCPServer class, which implements the Model Context Protocol
server infrastructure to serve database content to AI assistants.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from mcp.server import InitializationOptions, NotificationOptions, Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    EmbeddedResource,
    ImageContent,
    TextContent,
    Tool,
)

from whoop_sync.localdb.database import Database

logger = logging.getLogger(__name__)


class WhoopMCPServer:
    """Model Context Protocol server for Whoop Sync.

    Wraps the MCP server infrastructure and exposes tools to query
    the local SQLite database.

    Attributes:
        db_path: Path to the SQLite database file.
        server: The underlying MCP Server instance.
    """

    def __init__(self, db_path: str | Path) -> None:
        """Initialize the MCP server.

        Args:
            db_path: Path to the SQLite database file.
        """
        self.db_path = Path(db_path)
        self.server = Server("whoop-sync")
        self._tools: dict[str, dict[str, Any]] = {}

        # Register internal handlers
        self._setup_handlers()

        # Register default tools
        self._register_default_tools()

    def _setup_handlers(self) -> None:
        """Set up MCP request handlers."""

        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            """List available tools."""
            return [
                Tool(
                    name=name,
                    description=data["description"],
                    inputSchema=data["input_schema"],
                )
                for name, data in self._tools.items()
            ]

        @self.server.call_tool()
        async def call_tool(
            name: str, arguments: dict | None = None
        ) -> list[TextContent | ImageContent | EmbeddedResource]:
            """Execute a tool.

            Args:
                name: Name of the tool to execute.
                arguments: Arguments for the tool.

            Returns:
                List of content items (TextContent, etc).

            Raises:
                ValueError: If the tool is not found.
                Exception: If tool execution fails.
            """
            if name not in self._tools:
                raise ValueError(f"Tool not found: {name}")

            handler = self._tools[name]["handler"]
            if arguments is None:
                arguments = {}

            try:
                # We open a database connection for each tool call
                # This ensures fresh data and proper resource cleanup
                async with Database(self.db_path) as db:
                    result = await handler(db, **arguments)

                # Format result as TextContent if it's a string, else convert to string
                text = result if isinstance(result, str) else str(result)

                return [TextContent(type="text", text=text)]

            except Exception as e:
                logger.error(f"Error executing tool {name}: {e}")
                return [TextContent(type="text", text=f"Error: {str(e)}")]

    def register_tool(
        self,
        name: str,
        description: str,
        input_schema: dict[str, Any],
        handler: Callable[..., Awaitable[Any]],
    ) -> None:
        """Register a new tool.

        Args:
            name: Unique name of the tool.
            description: Description of what the tool does.
            input_schema: JSON Schema for tool arguments.
            handler: Async function to execute the tool. Must accept 'db' as first arg.
        """
        self._tools[name] = {
            "description": description,
            "input_schema": input_schema,
            "handler": handler,
        }
        logger.debug(f"Registered tool: {name}")

    def _register_default_tools(self) -> None:
        """Register built-in default tools."""

        async def get_database_schema(db: Database) -> str:
            """Get the database schema information."""
            tables = await db.fetch_all(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
            table_names = [t["name"] for t in tables]
            return f"Database contains tables: {', '.join(table_names)}"

        self.register_tool(
            name="get_database_schema",
            description="Get information about the database schema and tables.",
            input_schema={
                "type": "object",
                "properties": {},
            },
            handler=get_database_schema,
        )

    async def run(self) -> None:
        """Start the MCP server using stdio transport.

        This method blocks until the server stops.
        """
        async with stdio_server() as (read_stream, write_stream):
            logger.info("Starting MCP server on stdio")

            init_options = InitializationOptions(
                server_name="whoop-sync",
                server_version="0.1.0",
                capabilities=self.server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                )
            )

            await self.server.run(
                read_stream,
                write_stream,
                init_options,
            )
