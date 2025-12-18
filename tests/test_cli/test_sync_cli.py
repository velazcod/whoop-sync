"""Tests for whoop-sync CLI."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from click.testing import CliRunner

from whoop_sync.cli.sync_cli import main
from whoop_sync.core.config import Config


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def mock_config():
    config = MagicMock(spec=Config)
    config.profile_path = Path("/tmp/mock_profile")
    # Make database_path a Mock object so we can mock exists()
    mock_path = MagicMock(spec=Path)
    mock_path.__str__.return_value = "/tmp/mock_profile/health.db"
    config.database_path = mock_path
    
    config.config_file = Path("/tmp/mock_profile/config.json")
    config.is_configured.return_value = True
    config.has_token.return_value = True
    return config


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.AuthManager")
def test_login(mock_auth_manager_cls, mock_get_config, runner, mock_config):
    """Test login command."""
    mock_get_config.return_value = mock_config
    mock_auth_manager = mock_auth_manager_cls.return_value
    mock_auth_manager.authenticate = AsyncMock()
    
    result = runner.invoke(main, ["login", "--client-id", "id", "--client-secret", "secret"])
    
    assert result.exit_code == 0
    assert "Successfully authenticated!" in result.output
    mock_auth_manager.authenticate.assert_called_once()
    mock_config.save.assert_called_once()


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.WhoopSyncClient")
@patch("whoop_sync.cli.sync_cli.Database")
@patch("whoop_sync.cli.sync_cli.SyncManager")
def test_sync_default(
    mock_sync_manager_cls, 
    mock_database_cls, 
    mock_client_cls, 
    mock_get_config, 
    runner, 
    mock_config
):
    """Test sync command with defaults."""
    mock_get_config.return_value = mock_config
    
    # Mock context managers
    mock_client = AsyncMock()
    mock_client_cls.return_value.__aenter__.return_value = mock_client
    
    mock_db = AsyncMock()
    mock_database_cls.return_value.__aenter__.return_value = mock_db
    
    mock_sync_manager = mock_sync_manager_cls.return_value
    mock_sync_manager.sync_recent = AsyncMock(return_value={"cycles": 5, "sleeps": 5})
    
    result = runner.invoke(main, ["sync"])
    
    assert result.exit_code == 0
    assert "Syncing data..." in result.output
    assert "cycles: 5 records" in result.output
    mock_sync_manager.sync_recent.assert_called_once_with(days=7)


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.WhoopSyncClient")
@patch("whoop_sync.cli.sync_cli.Database")
@patch("whoop_sync.cli.sync_cli.SyncManager")
def test_sync_metrics(
    mock_sync_manager_cls, 
    mock_database_cls, 
    mock_client_cls, 
    mock_get_config, 
    runner, 
    mock_config
):
    """Test sync command with specific metrics."""
    mock_get_config.return_value = mock_config
    
    mock_client = AsyncMock()
    mock_client_cls.return_value.__aenter__.return_value = mock_client
    
    mock_db = AsyncMock()
    mock_database_cls.return_value.__aenter__.return_value = mock_db
    
    mock_sync_manager = mock_sync_manager_cls.return_value
    mock_sync_manager.sync_metric = AsyncMock(return_value=10)
    
    result = runner.invoke(main, ["sync", "--metrics", "sleep,recovery"])
    
    assert result.exit_code == 0
    assert mock_sync_manager.sync_metric.call_count == 2
    mock_sync_manager.sync_metric.assert_any_call("sleep", start=None, end=None)
    mock_sync_manager.sync_metric.assert_any_call("recovery", start=None, end=None)


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.Database")
def test_status(mock_database_cls, mock_get_config, runner, mock_config):
    """Test status command."""
    mock_get_config.return_value = mock_config
    mock_config.database_path.exists.return_value = True
    
    mock_db = AsyncMock()
    mock_database_cls.return_value.__aenter__.return_value = mock_db
    mock_db.table_exists.return_value = True
    mock_db.get_all_sync_status.return_value = {
        "cycles": {"last_sync_at": "2024-01-01T12:00:00", "records_synced": 100}
    }
    mock_db.fetch_value.return_value = 50
    
    result = runner.invoke(main, ["status"])
    
    assert result.exit_code == 0
    assert "Sync Status:" in result.output
    assert "cycles" in result.output
    assert "100" in result.output
    assert "cycles" in result.output # Table count
    assert "50" in result.output


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.Database")
def test_export_csv(mock_database_cls, mock_get_config, runner, mock_config, tmp_path):
    """Test export command to CSV."""
    mock_get_config.return_value = mock_config
    mock_config.database_path.exists.return_value = True
    
    mock_db = AsyncMock()
    mock_database_cls.return_value.__aenter__.return_value = mock_db
    mock_db.table_exists.return_value = True
    mock_db.fetch_all.return_value = [
        {"id": 1, "name": "test1"},
        {"id": 2, "name": "test2"}
    ]
    
    output_file = tmp_path / "output.csv"
    result = runner.invoke(main, ["export", "cycles", "--format", "csv", "--output", str(output_file)])
    
    assert result.exit_code == 0
    assert "Exporting 2 records" in result.output
    
    assert output_file.exists()
    content = output_file.read_text()
    assert "id,name" in content
    assert "1,test1" in content


@patch("whoop_sync.cli.sync_cli.get_config")
@patch("whoop_sync.cli.sync_cli.Database")
def test_export_json(mock_database_cls, mock_get_config, runner, mock_config, tmp_path):
    """Test export command to JSON."""
    mock_get_config.return_value = mock_config
    mock_config.database_path.exists.return_value = True
    
    mock_db = AsyncMock()
    mock_database_cls.return_value.__aenter__.return_value = mock_db
    mock_db.table_exists.return_value = True
    mock_db.fetch_all.return_value = [
        {"id": 1, "name": "test1"},
        {"id": 2, "name": "test2"}
    ]
    
    output_file = tmp_path / "output.json"
    result = runner.invoke(main, ["export", "cycles", "--format", "json", "--output", str(output_file)])
    
    assert result.exit_code == 0
    assert "Exporting 2 records" in result.output
    
    assert output_file.exists()
    import json
    content = json.loads(output_file.read_text())
    assert len(content) == 2
    assert content[0]["id"] == 1
