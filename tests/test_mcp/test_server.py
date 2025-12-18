import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from pathlib import Path
from whoop_sync.mcp.server import WhoopMCPServer
from mcp.types import Tool, TextContent

@pytest.fixture
def mock_db_path(tmp_path):
    return tmp_path / "test_health.db"

@pytest.fixture
def server(mock_db_path):
    # Mock Server to avoid actual MCP server instantiation issues if any
    with patch("whoop_sync.mcp.server.Server") as MockServer:
        srv = WhoopMCPServer(mock_db_path)
        yield srv

@pytest.mark.asyncio
async def test_server_initialization(server, mock_db_path):
    assert server.db_path == mock_db_path
    # Check default tool registration
    assert "get_database_schema" in server._tools

def test_register_tool(server):
    async def dummy_handler(db):
        return "result"
        
    server.register_tool(
        name="test_tool",
        description="A test tool",
        input_schema={"type": "object"},
        handler=dummy_handler
    )
    
    assert "test_tool" in server._tools
    assert server._tools["test_tool"]["description"] == "A test tool"

@pytest.mark.asyncio
async def test_get_database_schema_handler(server):
    # Extract the handler
    handler = server._tools["get_database_schema"]["handler"]
    
    # Mock DB
    mock_db = AsyncMock()
    # Mock fetch_all response
    mock_db.fetch_all.return_value = [
        {"name": "users"},
        {"name": "sleeps"}
    ]
    # Mock get_table_info response
    mock_db.get_table_info.return_value = [
        {"name": "id", "type": "INTEGER", "notnull": 1, "pk": 1},
        {"name": "data", "type": "TEXT", "notnull": 0, "pk": 0}
    ]
    
    result = await handler(mock_db)
    
    assert "users" in result
    assert "sleeps" in result
    assert "Database Schema" in result
    assert "id: INTEGER" in result

@pytest.mark.asyncio
async def test_call_tool_integration(server):
    """Test the tool execution flow via the internal handler registry."""
    # We can't easily test the @server.call_tool decorated function because it's local
    # but we can verify the logic by running what the handler would run
    
    # Let's verify that the tool handler is correctly registered and callable
    handler = server._tools["get_database_schema"]["handler"]
    assert callable(handler)
    
    # Verify we can execute it with a mock DB
    with patch("whoop_sync.mcp.server.Database") as MockDatabase:
        mock_db_instance = MockDatabase.return_value
        mock_db_instance.__aenter__.return_value = AsyncMock()
        mock_db_instance.__aenter__.return_value.fetch_all.return_value = [{"name": "test_table"}]
        
        # Manually invoke the handler logic (simulation)
        result = await handler(mock_db_instance.__aenter__.return_value)
        assert "test_table" in result
