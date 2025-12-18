"""Tests for the MCP CLI."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from click.testing import CliRunner

from whoop_sync.cli.mcp_cli import main


@pytest.fixture
def runner():
    """Create a Click CLI runner."""
    return CliRunner()


@pytest.fixture
def mock_config():
    """Mock configuration."""
    with patch("whoop_sync.cli.mcp_cli.get_config") as mock:
        config = MagicMock()
        config.profile_path = Path("/mock/profile")
        
        # Mock database_path as a Mock object to control exists()
        db_path_mock = MagicMock(spec=Path)
        db_path_mock.exists.return_value = True
        db_path_mock.__str__.return_value = "/mock/profile/health.db"
        # Need to support stat().st_size
        db_path_mock.stat.return_value.st_size = 1024
        
        config.database_path = db_path_mock
        mock.return_value = config
        yield mock


@pytest.fixture
def mock_database():
    """Mock database."""
    with patch("whoop_sync.cli.mcp_cli.Database") as mock:
        db_instance = AsyncMock()
        mock.return_value = db_instance
        # Setup context manager
        db_instance.__aenter__.return_value = db_instance
        db_instance.__aexit__.return_value = None
        yield mock


@pytest.fixture
def mock_server():
    """Mock MCP server."""
    with patch("whoop_sync.cli.mcp_cli.WhoopMCPServer") as mock:
        server_instance = AsyncMock()
        mock.return_value = server_instance
        yield mock


def test_main_group(runner):
    """Test the main command group."""
    result = runner.invoke(main, ["--help"])
    assert result.exit_code == 0
    assert "WHOOP MCP Server CLI" in result.output
    assert "server" in result.output
    assert "info" in result.output
    assert "config" in result.output


def test_config_command(runner):
    """Test the config command."""
    result = runner.invoke(main, ["config"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    assert "mcpServers" in data
    assert "whoop-health" in data["mcpServers"]
    assert data["mcpServers"]["whoop-health"]["command"] == "whoop-mcp"
    assert data["mcpServers"]["whoop-health"]["args"] == ["server"]


def test_config_command_with_profile(runner):
    """Test the config command with profile path."""
    profile_path = "/custom/path"
    result = runner.invoke(main, ["--profile-path", profile_path, "config"])
    assert result.exit_code == 0
    data = json.loads(result.output)
    args = data["mcpServers"]["whoop-health"]["args"]
    assert args == ["--profile-path", profile_path, "server"]


def test_server_command(runner, mock_config, mock_server):
    """Test the server command."""
    result = runner.invoke(main, ["server"])
    
    assert result.exit_code == 0
    mock_config.assert_called_once()
    mock_server.assert_called_once_with(mock_config.return_value.database_path)
    mock_server.return_value.run.assert_called_once()


def test_server_command_no_db(runner, mock_config, mock_server):
    """Test the server command when DB is missing."""
    mock_config.return_value.database_path.exists.return_value = False
    
    result = runner.invoke(main, ["server"])
    
    assert result.exit_code == 1
    assert "Database not found" in result.stderr
    mock_server.assert_not_called()


def test_info_command(runner, mock_config, mock_database):
    """Test the info command."""
    # Setup mock data
    db_instance = mock_database.return_value
    
    # Mock table_exists calls
    async def side_effect_table_exists(table_name):
        return table_name in ["users", "cycles", "sync_status"]
    db_instance.table_exists.side_effect = side_effect_table_exists
    
    # Mock fetch_value for counts
    db_instance.fetch_value.side_effect = [1, 100]  # users count, cycles count
    
    # Mock fetch_all for sync status
    db_instance.fetch_all.return_value = [
        {"metric_type": "cycle", "last_sync_at": "2023-01-01T12:00:00"}
    ]
    
    # Mock file size
    stat_mock = MagicMock()
    stat_mock.st_size = 1024 * 1024 * 1.5  # 1.5 MB
    mock_config.return_value.database_path.stat.return_value = stat_mock

    result = runner.invoke(main, ["info"])
    
    assert result.exit_code == 0
    assert "WHOOP MCP Server Info" in result.output
    assert "1.5 MB" in result.output
    assert "users" in result.output
    assert "cycles" in result.output
    assert "cycle" in result.output  # sync status
    assert "2023-01-01 12:00:00" in result.output


def test_info_command_no_db(runner, mock_config):
    """Test the info command when DB is missing."""
    mock_config.return_value.database_path.exists.return_value = False
    
    result = runner.invoke(main, ["info"])
    
    assert result.exit_code == 0
    assert "Database file not found" in result.output

