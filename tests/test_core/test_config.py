"""Tests for whoop_sync.core.config module."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

from whoop_sync.core.config import (
    CONFIG_FILE_NAME,
    DEFAULT_DB_NAME,
    DEFAULT_PROFILE_PATH,
    DEFAULT_REDIRECT_URI,
    ENV_CLIENT_ID,
    ENV_CLIENT_SECRET,
    ENV_DB_PATH,
    ENV_PROFILE_PATH,
    TOKEN_FILE_NAME,
    Config,
    get_config,
)


class TestConfig:
    """Tests for the Config class."""

    def test_default_values(self) -> None:
        """Test Config with default values."""
        config = Config()
        assert config.profile_path == DEFAULT_PROFILE_PATH
        assert config.client_id is None
        assert config.client_secret is None
        assert config.redirect_uri == DEFAULT_REDIRECT_URI
        assert config.db_path is None

    def test_custom_values(self, tmp_path: Path) -> None:
        """Test Config with custom values."""
        config = Config(
            profile_path=tmp_path,
            client_id="test_id",
            client_secret="test_secret",
            redirect_uri="http://custom:8080/callback",
            db_path=tmp_path / "custom.db",
        )
        assert config.profile_path == tmp_path
        assert config.client_id == "test_id"
        assert config.client_secret == "test_secret"
        assert config.redirect_uri == "http://custom:8080/callback"
        assert config.db_path == tmp_path / "custom.db"

    def test_config_file_property(self, tmp_path: Path) -> None:
        """Test config_file property returns correct path."""
        config = Config(profile_path=tmp_path)
        assert config.config_file == tmp_path / CONFIG_FILE_NAME

    def test_token_file_property(self, tmp_path: Path) -> None:
        """Test token_file property returns correct path."""
        config = Config(profile_path=tmp_path)
        assert config.token_file == tmp_path / TOKEN_FILE_NAME

    def test_database_path_default(self, tmp_path: Path) -> None:
        """Test database_path returns profile-based path when db_path is None."""
        config = Config(profile_path=tmp_path)
        assert config.database_path == tmp_path / DEFAULT_DB_NAME

    def test_database_path_custom(self, tmp_path: Path) -> None:
        """Test database_path returns custom path when db_path is set."""
        custom_db = tmp_path / "custom.db"
        config = Config(profile_path=tmp_path, db_path=custom_db)
        assert config.database_path == custom_db

    def test_logs_dir_property(self, tmp_path: Path) -> None:
        """Test logs_dir property returns correct path."""
        config = Config(profile_path=tmp_path)
        assert config.logs_dir == tmp_path / "logs"

    def test_ensure_profile_dir(self, tmp_path: Path) -> None:
        """Test ensure_profile_dir creates the directory."""
        profile_path = tmp_path / "new_profile"
        config = Config(profile_path=profile_path)
        assert not profile_path.exists()
        config.ensure_profile_dir()
        assert profile_path.exists()

    def test_ensure_logs_dir(self, tmp_path: Path) -> None:
        """Test ensure_logs_dir creates the logs directory."""
        config = Config(profile_path=tmp_path)
        logs_dir = config.logs_dir
        assert not logs_dir.exists()
        config.ensure_logs_dir()
        assert logs_dir.exists()

    def test_save_config(self, tmp_path: Path) -> None:
        """Test saving configuration to JSON file."""
        config = Config(
            profile_path=tmp_path,
            client_id="test_id",
            client_secret="test_secret",
            redirect_uri="http://custom:8080/callback",
        )
        config.save()

        assert config.config_file.exists()
        with open(config.config_file) as f:
            saved_data = json.load(f)

        assert saved_data["client_id"] == "test_id"
        assert saved_data["client_secret"] == "test_secret"
        assert saved_data["redirect_uri"] == "http://custom:8080/callback"

    def test_save_config_excludes_none(self, tmp_path: Path) -> None:
        """Test that save excludes None values."""
        config = Config(profile_path=tmp_path)
        config.save()

        with open(config.config_file) as f:
            saved_data = json.load(f)

        assert "client_id" not in saved_data
        assert "client_secret" not in saved_data

    def test_is_configured_true(self) -> None:
        """Test is_configured returns True when credentials are set."""
        config = Config(client_id="test_id", client_secret="test_secret")
        assert config.is_configured() is True

    def test_is_configured_false_missing_id(self) -> None:
        """Test is_configured returns False when client_id is missing."""
        config = Config(client_secret="test_secret")
        assert config.is_configured() is False

    def test_is_configured_false_missing_secret(self) -> None:
        """Test is_configured returns False when client_secret is missing."""
        config = Config(client_id="test_id")
        assert config.is_configured() is False

    def test_has_token_true(self, tmp_path: Path) -> None:
        """Test has_token returns True when token file exists."""
        config = Config(profile_path=tmp_path)
        config.token_file.parent.mkdir(parents=True, exist_ok=True)
        config.token_file.write_text("{}")
        assert config.has_token() is True

    def test_has_token_false(self, tmp_path: Path) -> None:
        """Test has_token returns False when token file doesn't exist."""
        config = Config(profile_path=tmp_path)
        assert config.has_token() is False


class TestGetConfig:
    """Tests for the get_config function."""

    def test_defaults(self) -> None:
        """Test get_config with no overrides returns defaults."""
        with patch.dict(os.environ, {}, clear=True):
            # Clear any existing env vars
            for key in [
                ENV_PROFILE_PATH,
                ENV_CLIENT_ID,
                ENV_CLIENT_SECRET,
                ENV_DB_PATH,
            ]:
                os.environ.pop(key, None)

            config = get_config()

        assert config.profile_path == DEFAULT_PROFILE_PATH
        assert config.client_id is None
        assert config.client_secret is None
        assert config.redirect_uri == DEFAULT_REDIRECT_URI

    def test_explicit_args_override_all(self, tmp_path: Path) -> None:
        """Test that explicit arguments override everything."""
        # Create a JSON config file with different values
        profile_path = tmp_path / "profile"
        profile_path.mkdir()
        config_file = profile_path / CONFIG_FILE_NAME
        config_file.write_text(
            json.dumps(
                {
                    "client_id": "json_id",
                    "client_secret": "json_secret",
                    "redirect_uri": "http://json/callback",
                }
            )
        )

        # Set env vars with different values
        env_vars = {
            ENV_PROFILE_PATH: str(tmp_path / "env_profile"),
            ENV_CLIENT_ID: "env_id",
            ENV_CLIENT_SECRET: "env_secret",
        }

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config(
                profile_path=profile_path,
                client_id="explicit_id",
                client_secret="explicit_secret",
                redirect_uri="http://explicit/callback",
            )

        # Explicit args should win
        assert config.profile_path == profile_path
        assert config.client_id == "explicit_id"
        assert config.client_secret == "explicit_secret"
        assert config.redirect_uri == "http://explicit/callback"

    def test_env_vars_override_json(self, tmp_path: Path) -> None:
        """Test that environment variables override JSON config."""
        # Create a JSON config file
        profile_path = tmp_path / "profile"
        profile_path.mkdir()
        config_file = profile_path / CONFIG_FILE_NAME
        config_file.write_text(
            json.dumps(
                {
                    "client_id": "json_id",
                    "client_secret": "json_secret",
                }
            )
        )

        # Set env vars
        env_vars = {
            ENV_PROFILE_PATH: str(profile_path),
            ENV_CLIENT_ID: "env_id",
            ENV_CLIENT_SECRET: "env_secret",
        }

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config()

        # Env vars should win over JSON
        assert config.client_id == "env_id"
        assert config.client_secret == "env_secret"

    def test_json_config_loaded(self, tmp_path: Path) -> None:
        """Test that JSON config is loaded when no overrides."""
        profile_path = tmp_path / "profile"
        profile_path.mkdir()
        config_file = profile_path / CONFIG_FILE_NAME
        config_file.write_text(
            json.dumps(
                {
                    "client_id": "json_id",
                    "client_secret": "json_secret",
                    "redirect_uri": "http://json/callback",
                }
            )
        )

        # Clear env vars
        with patch.dict(os.environ, {}, clear=True):
            for key in [
                ENV_PROFILE_PATH,
                ENV_CLIENT_ID,
                ENV_CLIENT_SECRET,
                ENV_DB_PATH,
            ]:
                os.environ.pop(key, None)

            config = get_config(profile_path=profile_path)

        assert config.client_id == "json_id"
        assert config.client_secret == "json_secret"
        assert config.redirect_uri == "http://json/callback"

    def test_db_path_from_env(self, tmp_path: Path) -> None:
        """Test that db_path can be set via environment variable."""
        db_path = tmp_path / "custom.db"
        env_vars = {ENV_DB_PATH: str(db_path)}

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config()

        assert config.db_path == db_path
        assert config.database_path == db_path

    def test_db_path_explicit_override(self, tmp_path: Path) -> None:
        """Test that explicit db_path overrides env var."""
        env_db = tmp_path / "env.db"
        explicit_db = tmp_path / "explicit.db"

        env_vars = {ENV_DB_PATH: str(env_db)}

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config(db_path=explicit_db)

        assert config.db_path == explicit_db
        assert config.database_path == explicit_db

    def test_missing_json_file(self, tmp_path: Path) -> None:
        """Test that missing JSON config file doesn't cause errors."""
        profile_path = tmp_path / "nonexistent"

        with patch.dict(os.environ, {}, clear=True):
            for key in [
                ENV_PROFILE_PATH,
                ENV_CLIENT_ID,
                ENV_CLIENT_SECRET,
                ENV_DB_PATH,
            ]:
                os.environ.pop(key, None)

            config = get_config(profile_path=profile_path)

        assert config.profile_path == profile_path
        assert config.client_id is None
        assert config.client_secret is None

    def test_invalid_json_file(self, tmp_path: Path) -> None:
        """Test that invalid JSON config file is handled gracefully."""
        profile_path = tmp_path / "profile"
        profile_path.mkdir()
        config_file = profile_path / CONFIG_FILE_NAME
        config_file.write_text("not valid json {{{")

        with patch.dict(os.environ, {}, clear=True):
            for key in [
                ENV_PROFILE_PATH,
                ENV_CLIENT_ID,
                ENV_CLIENT_SECRET,
                ENV_DB_PATH,
            ]:
                os.environ.pop(key, None)

            config = get_config(profile_path=profile_path)

        # Should return defaults, not crash
        assert config.client_id is None
        assert config.client_secret is None

    def test_profile_path_from_env(self, tmp_path: Path) -> None:
        """Test that profile_path can be set via environment variable."""
        env_profile = tmp_path / "env_profile"
        env_vars = {ENV_PROFILE_PATH: str(env_profile)}

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config()

        assert config.profile_path == env_profile

    def test_profile_path_explicit_override(self, tmp_path: Path) -> None:
        """Test that explicit profile_path overrides env var."""
        env_profile = tmp_path / "env_profile"
        explicit_profile = tmp_path / "explicit_profile"

        env_vars = {ENV_PROFILE_PATH: str(env_profile)}

        with patch.dict(os.environ, env_vars, clear=False):
            config = get_config(profile_path=explicit_profile)

        assert config.profile_path == explicit_profile
