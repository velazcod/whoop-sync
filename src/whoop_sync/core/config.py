"""Configuration management for whoop-sync.

Handles loading configuration from environment variables and JSON files,
with support for multiple profiles.

Priority order (highest to lowest):
1. Environment variables (WHOOP_CLIENT_ID, WHOOP_CLIENT_SECRET, etc.)
2. JSON config file (~/.whoop-sync/config.json or custom profile path)
3. Default values
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

# Default paths and values
DEFAULT_PROFILE_PATH = Path.home() / ".whoop-sync"
DEFAULT_REDIRECT_URI = "http://localhost:8338/callback"
DEFAULT_DB_NAME = "health.db"
CONFIG_FILE_NAME = "config.json"
TOKEN_FILE_NAME = "oauth_token.json"


# Environment variable names
ENV_PROFILE_PATH = "WHOOP_SYNC_PROFILE_PATH"
ENV_DB_PATH = "WHOOP_SYNC_DB_PATH"
ENV_CLIENT_ID = "WHOOP_CLIENT_ID"
ENV_CLIENT_SECRET = "WHOOP_CLIENT_SECRET"


class Config(BaseModel):
    """Configuration for whoop-sync.

    Attributes:
        profile_path: Path to the profile directory containing config and data files.
        client_id: WHOOP OAuth client ID.
        client_secret: WHOOP OAuth client secret.
        redirect_uri: OAuth redirect URI (default: http://localhost:8338/callback).
        db_path: Path to the SQLite database file.
    """

    profile_path: Path = Field(default_factory=lambda: DEFAULT_PROFILE_PATH)
    client_id: str | None = None
    client_secret: str | None = None
    redirect_uri: str = DEFAULT_REDIRECT_URI
    db_path: Path | None = None

    model_config = {"arbitrary_types_allowed": True}

    @property
    def config_file(self) -> Path:
        """Path to the config.json file."""
        return self.profile_path / CONFIG_FILE_NAME

    @property
    def token_file(self) -> Path:
        """Path to the oauth_token.json file."""
        return self.profile_path / TOKEN_FILE_NAME

    @property
    def database_path(self) -> Path:
        """Path to the SQLite database file.

        Returns db_path if explicitly set, otherwise returns
        {profile_path}/health.db.
        """
        if self.db_path is not None:
            return self.db_path
        return self.profile_path / DEFAULT_DB_NAME

    @property
    def logs_dir(self) -> Path:
        """Path to the logs directory."""
        return self.profile_path / "logs"

    def ensure_profile_dir(self) -> None:
        """Create the profile directory if it doesn't exist."""
        self.profile_path.mkdir(parents=True, exist_ok=True)

    def ensure_logs_dir(self) -> None:
        """Create the logs directory if it doesn't exist."""
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    def save(self) -> None:
        """Save configuration to the config file.

        Only saves client_id, client_secret, and redirect_uri.
        Does not save sensitive tokens or computed paths.
        """
        self.ensure_profile_dir()
        config_data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
        }
        # Remove None values
        config_data = {k: v for k, v in config_data.items() if v is not None}
        with open(self.config_file, "w") as f:
            json.dump(config_data, f, indent=2)

    def is_configured(self) -> bool:
        """Check if the configuration has required OAuth credentials."""
        return self.client_id is not None and self.client_secret is not None

    def has_token(self) -> bool:
        """Check if an OAuth token file exists."""
        return self.token_file.exists()


def _load_json_config(config_file: Path) -> dict[str, Any]:
    """Load configuration from a JSON file.

    Args:
        config_file: Path to the config.json file.

    Returns:
        Dictionary with configuration values, or empty dict if file doesn't exist.
    """
    if not config_file.exists():
        return {}

    try:
        with open(config_file) as f:
            data: dict[str, Any] = json.load(f)
            return data
    except (json.JSONDecodeError, OSError):
        return {}


def get_config(
    profile_path: str | Path | None = None,
    client_id: str | None = None,
    client_secret: str | None = None,
    redirect_uri: str | None = None,
    db_path: str | Path | None = None,
) -> Config:
    """Get configuration with priority: explicit args > env vars > JSON file > defaults.

    Args:
        profile_path: Override profile directory path.
        client_id: Override OAuth client ID.
        client_secret: Override OAuth client secret.
        redirect_uri: Override OAuth redirect URI.
        db_path: Override database file path.

    Returns:
        Config instance with merged configuration.
    """
    # Step 1: Determine profile path (explicit > env > default)
    if profile_path is not None:
        resolved_profile_path = Path(profile_path)
    elif ENV_PROFILE_PATH in os.environ:
        resolved_profile_path = Path(os.environ[ENV_PROFILE_PATH])
    else:
        resolved_profile_path = DEFAULT_PROFILE_PATH

    # Step 2: Load JSON config from profile directory
    config_file = resolved_profile_path / CONFIG_FILE_NAME
    json_config = _load_json_config(config_file)

    # Step 3: Resolve each setting with priority: explicit > env > JSON > default

    # Client ID
    resolved_client_id: str | None = None
    if client_id is not None:
        resolved_client_id = client_id
    elif ENV_CLIENT_ID in os.environ:
        resolved_client_id = os.environ[ENV_CLIENT_ID]
    elif "client_id" in json_config:
        resolved_client_id = json_config["client_id"]

    # Client Secret
    resolved_client_secret: str | None = None
    if client_secret is not None:
        resolved_client_secret = client_secret
    elif ENV_CLIENT_SECRET in os.environ:
        resolved_client_secret = os.environ[ENV_CLIENT_SECRET]
    elif "client_secret" in json_config:
        resolved_client_secret = json_config["client_secret"]

    # Redirect URI
    resolved_redirect_uri = DEFAULT_REDIRECT_URI
    if redirect_uri is not None:
        resolved_redirect_uri = redirect_uri
    elif "redirect_uri" in json_config:
        resolved_redirect_uri = json_config["redirect_uri"]

    # Database path (explicit > env > None, which means use profile default)
    resolved_db_path: Path | None = None
    if db_path is not None:
        resolved_db_path = Path(db_path)
    elif ENV_DB_PATH in os.environ:
        resolved_db_path = Path(os.environ[ENV_DB_PATH])

    return Config(
        profile_path=resolved_profile_path,
        client_id=resolved_client_id,
        client_secret=resolved_client_secret,
        redirect_uri=resolved_redirect_uri,
        db_path=resolved_db_path,
    )
