"""Tests for whoop_sync.core.auth module."""

from __future__ import annotations

import json
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs, urlencode, urlparse

import pytest

from whoop_sync.core.auth import (
    AUTH_URL,
    DEFAULT_OAUTH_PORT,
    DEFAULT_SCOPES,
    TOKEN_EXPIRY_BUFFER_SECONDS,
    TOKEN_URL,
    AuthenticationError,
    AuthManager,
    OAuthCallbackError,
    OAuthServer,
    OAuthToken,
    TokenRefreshError,
    _OAuthCallbackHandler,
)
from whoop_sync.core.config import Config


# =============================================================================
# Test Helpers
# =============================================================================


def create_mock_aiohttp_session(
    response_status: int = 200,
    response_json: dict[str, Any] | None = None,
    response_text: str = "",
) -> MagicMock:
    """Create a mock aiohttp ClientSession with proper async context managers.

    Args:
        response_status: HTTP status code for the response
        response_json: JSON data to return from response.json()
        response_text: Text to return from response.text()

    Returns:
        A mock that can be used as aiohttp.ClientSession
    """

    class MockResponse:
        """Mock response that works with async context manager."""

        def __init__(self) -> None:
            self.status = response_status

        async def json(self) -> dict[str, Any] | None:
            return response_json

        async def text(self) -> str:
            return response_text

        async def __aenter__(self) -> "MockResponse":
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

    class MockSession:
        """Mock session that returns MockResponse from post()."""

        def post(self, url: str, **kwargs: Any) -> MockResponse:
            return MockResponse()

        async def __aenter__(self) -> "MockSession":
            return self

        async def __aexit__(self, *args: Any) -> None:
            pass

    return MagicMock(return_value=MockSession())


# =============================================================================
# OAuthToken Tests
# =============================================================================


class TestOAuthToken:
    """Tests for the OAuthToken model."""

    def test_create_token_with_defaults(self) -> None:
        """Test creating a token with default values."""
        token = OAuthToken(access_token="test_access_token")

        assert token.access_token == "test_access_token"
        assert token.refresh_token is None
        assert token.expires_in == 3600
        assert token.token_type == "Bearer"
        assert token.scopes == DEFAULT_SCOPES
        assert token.created_at is not None

    def test_create_token_with_all_values(self) -> None:
        """Test creating a token with all values specified."""
        created = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        token = OAuthToken(
            access_token="access",
            refresh_token="refresh",
            expires_in=7200,
            token_type="Bearer",
            scopes=["read:profile", "read:recovery"],
            created_at=created,
        )

        assert token.access_token == "access"
        assert token.refresh_token == "refresh"
        assert token.expires_in == 7200
        assert token.token_type == "Bearer"
        assert token.scopes == ["read:profile", "read:recovery"]
        assert token.created_at == created

    def test_expires_at_property(self) -> None:
        """Test that expires_at is calculated correctly."""
        created = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=created,
        )

        expected_expiry = datetime(2024, 1, 1, 13, 0, 0, tzinfo=timezone.utc)
        assert token.expires_at == expected_expiry

    def test_is_expired_false_when_fresh(self) -> None:
        """Test is_expired returns False for fresh tokens."""
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=datetime.now(timezone.utc),
        )

        assert token.is_expired is False

    def test_is_expired_true_when_expired(self) -> None:
        """Test is_expired returns True for expired tokens."""
        # Create token that expired an hour ago
        old_time = datetime.now(timezone.utc) - timedelta(hours=2)
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=old_time,
        )

        assert token.is_expired is True

    def test_is_expired_true_within_buffer(self) -> None:
        """Test is_expired returns True within the expiry buffer."""
        # Create token that will expire in 30 seconds (within the 60-second buffer)
        almost_expired_time = datetime.now(timezone.utc) - timedelta(
            seconds=3600 - 30  # 30 seconds until expiry
        )
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=almost_expired_time,
        )

        assert token.is_expired is True

    def test_is_expired_false_outside_buffer(self) -> None:
        """Test is_expired returns False when outside the buffer."""
        # Create token that will expire in 120 seconds (outside the 60-second buffer)
        token_time = datetime.now(timezone.utc) - timedelta(
            seconds=3600 - 120  # 120 seconds until expiry
        )
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=token_time,
        )

        assert token.is_expired is False

    def test_time_until_expiry(self) -> None:
        """Test time_until_expiry returns correct timedelta."""
        created = datetime.now(timezone.utc)
        token = OAuthToken(
            access_token="test",
            expires_in=3600,
            created_at=created,
        )

        time_left = token.time_until_expiry
        # Should be close to 1 hour (allowing for test execution time)
        assert 3595 < time_left.total_seconds() <= 3600

    def test_save_token(self, tmp_path: Path) -> None:
        """Test saving token to a file."""
        token_file = tmp_path / "oauth_token.json"
        created = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        token = OAuthToken(
            access_token="access",
            refresh_token="refresh",
            expires_in=3600,
            scopes=["read:profile"],
            created_at=created,
        )

        token.save(token_file)

        assert token_file.exists()
        with open(token_file) as f:
            data = json.load(f)

        assert data["access_token"] == "access"
        assert data["refresh_token"] == "refresh"
        assert data["expires_in"] == 3600
        assert data["scopes"] == ["read:profile"]
        assert data["created_at"] == "2024-01-01T12:00:00+00:00"

    def test_save_token_creates_parent_dirs(self, tmp_path: Path) -> None:
        """Test that save creates parent directories if they don't exist."""
        token_file = tmp_path / "nested" / "dirs" / "token.json"
        token = OAuthToken(access_token="test")

        token.save(token_file)

        assert token_file.exists()

    def test_load_token(self, tmp_path: Path) -> None:
        """Test loading token from a file."""
        token_file = tmp_path / "oauth_token.json"
        data = {
            "access_token": "loaded_access",
            "refresh_token": "loaded_refresh",
            "expires_in": 7200,
            "token_type": "Bearer",
            "scopes": ["read:recovery"],
            "created_at": "2024-01-01T12:00:00+00:00",
        }
        with open(token_file, "w") as f:
            json.dump(data, f)

        token = OAuthToken.load(token_file)

        assert token is not None
        assert token.access_token == "loaded_access"
        assert token.refresh_token == "loaded_refresh"
        assert token.expires_in == 7200
        assert token.scopes == ["read:recovery"]
        assert token.created_at == datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

    def test_load_token_file_not_found(self, tmp_path: Path) -> None:
        """Test load returns None when file doesn't exist."""
        token_file = tmp_path / "nonexistent.json"
        token = OAuthToken.load(token_file)
        assert token is None

    def test_load_token_invalid_json(self, tmp_path: Path) -> None:
        """Test load returns None for invalid JSON."""
        token_file = tmp_path / "invalid.json"
        token_file.write_text("not valid json {{{")

        token = OAuthToken.load(token_file)
        assert token is None

    def test_load_token_missing_required_field(self, tmp_path: Path) -> None:
        """Test load returns None when required field is missing."""
        token_file = tmp_path / "incomplete.json"
        data = {"refresh_token": "refresh"}  # Missing access_token
        with open(token_file, "w") as f:
            json.dump(data, f)

        token = OAuthToken.load(token_file)
        assert token is None

    def test_to_whoopy_token(self) -> None:
        """Test conversion to whoopy TokenInfo format."""
        created = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        token = OAuthToken(
            access_token="access",
            refresh_token="refresh",
            expires_in=3600,
            token_type="Bearer",
            scopes=["read:profile"],
            created_at=created,
        )

        whoopy_token = token.to_whoopy_token()

        assert whoopy_token.access_token == "access"
        assert whoopy_token.refresh_token == "refresh"
        assert whoopy_token.expires_in == 3600
        assert whoopy_token.token_type == "Bearer"
        assert whoopy_token.scopes == ["read:profile"]
        assert whoopy_token.created_at == created

    def test_from_whoopy_token(self) -> None:
        """Test creation from whoopy TokenInfo."""
        from whoopy.utils import TokenInfo

        created = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        whoopy_token = TokenInfo(
            access_token="access",
            refresh_token="refresh",
            expires_in=3600,
            token_type="Bearer",
            scopes=["read:profile"],
            created_at=created,
        )

        token = OAuthToken.from_whoopy_token(whoopy_token)

        assert token.access_token == "access"
        assert token.refresh_token == "refresh"
        assert token.expires_in == 3600
        assert token.token_type == "Bearer"
        assert token.scopes == ["read:profile"]
        assert token.created_at == created


# =============================================================================
# OAuthServer Tests
# =============================================================================


class TestOAuthServer:
    """Tests for the OAuthServer class."""

    def test_default_port(self) -> None:
        """Test server uses default port."""
        server = OAuthServer()
        assert server.port == DEFAULT_OAUTH_PORT

    def test_custom_port(self) -> None:
        """Test server uses custom port."""
        server = OAuthServer(port=9999)
        assert server.port == 9999

    def test_callback_url(self) -> None:
        """Test callback_url property."""
        server = OAuthServer(port=8338)
        assert server.callback_url == "http://localhost:8338/callback"

    def test_start_and_stop(self) -> None:
        """Test server can be started and stopped."""
        server = OAuthServer(port=18338)  # Use non-standard port to avoid conflicts

        server.start()
        assert server._server is not None
        assert server._thread is not None

        server.stop()
        assert server._server is None
        assert server._thread is None

    def test_start_twice_raises_error(self) -> None:
        """Test starting an already running server raises error."""
        server = OAuthServer(port=18339)
        server.start()

        try:
            with pytest.raises(RuntimeError, match="Server already running"):
                server.start()
        finally:
            server.stop()

    def test_context_manager(self) -> None:
        """Test server works as context manager."""
        with OAuthServer(port=18340) as server:
            assert server._server is not None

        assert server._server is None

    def test_wait_for_callback_timeout(self) -> None:
        """Test wait_for_callback times out."""
        server = OAuthServer(port=18341)

        with pytest.raises(OAuthCallbackError, match="timed out"):
            server.wait_for_callback(timeout=0.5)

    def test_wait_for_callback_success(self) -> None:
        """Test wait_for_callback returns code on success."""
        server = OAuthServer(port=18342)
        server.start()

        # Simulate callback in a separate thread
        def simulate_callback() -> None:
            time.sleep(0.1)
            _OAuthCallbackHandler.auth_code = "test_code"

        thread = threading.Thread(target=simulate_callback)
        thread.start()

        try:
            code = server.wait_for_callback(timeout=2)
            assert code == "test_code"
        finally:
            thread.join()
            # Reset handler state
            _OAuthCallbackHandler.auth_code = None

    def test_wait_for_callback_error(self) -> None:
        """Test wait_for_callback raises on OAuth error."""
        server = OAuthServer(port=18343)
        server.start()

        # Simulate error callback in a separate thread
        def simulate_error() -> None:
            time.sleep(0.1)
            _OAuthCallbackHandler.error = "access_denied"
            _OAuthCallbackHandler.error_description = "User denied access"

        thread = threading.Thread(target=simulate_error)
        thread.start()

        try:
            with pytest.raises(OAuthCallbackError, match="access_denied"):
                server.wait_for_callback(timeout=2)
        finally:
            thread.join()
            # Reset handler state
            _OAuthCallbackHandler.error = None
            _OAuthCallbackHandler.error_description = None


# =============================================================================
# AuthManager Tests
# =============================================================================


class TestAuthManager:
    """Tests for the AuthManager class."""

    @pytest.fixture
    def config(self, tmp_path: Path) -> Config:
        """Create a test config."""
        return Config(
            profile_path=tmp_path,
            client_id="test_client_id",
            client_secret="test_client_secret",
            redirect_uri="http://localhost:8338/callback",
        )

    def test_init_with_valid_config(self, config: Config) -> None:
        """Test AuthManager initialization with valid config."""
        auth_manager = AuthManager(config)

        assert auth_manager.client_id == "test_client_id"
        assert auth_manager.client_secret == "test_client_secret"
        assert auth_manager.redirect_uri == "http://localhost:8338/callback"

    def test_init_missing_client_id(self, tmp_path: Path) -> None:
        """Test AuthManager raises error when client_id is missing."""
        config = Config(
            profile_path=tmp_path,
            client_secret="test_secret",
        )

        with pytest.raises(ValueError, match="OAuth credentials required"):
            AuthManager(config)

    def test_init_missing_client_secret(self, tmp_path: Path) -> None:
        """Test AuthManager raises error when client_secret is missing."""
        config = Config(
            profile_path=tmp_path,
            client_id="test_id",
        )

        with pytest.raises(ValueError, match="OAuth credentials required"):
            AuthManager(config)

    def test_get_authorization_url(self, config: Config) -> None:
        """Test authorization URL generation."""
        auth_manager = AuthManager(config)

        url = auth_manager.get_authorization_url(state="test_state")

        parsed = urlparse(url)
        assert parsed.scheme == "https"
        assert parsed.netloc == "api.prod.whoop.com"
        assert parsed.path == "/oauth/oauth2/auth"

        query_params = parse_qs(parsed.query)
        assert query_params["response_type"] == ["code"]
        assert query_params["client_id"] == ["test_client_id"]
        assert query_params["redirect_uri"] == ["http://localhost:8338/callback"]
        assert query_params["state"] == ["test_state"]
        assert "scope" in query_params

    def test_get_authorization_url_generates_state(self, config: Config) -> None:
        """Test authorization URL generates state when not provided."""
        auth_manager = AuthManager(config)

        url = auth_manager.get_authorization_url()

        parsed = urlparse(url)
        query_params = parse_qs(parsed.query)
        assert "state" in query_params
        # State should be a UUID
        state = query_params["state"][0]
        assert len(state) == 36  # UUID format

    @pytest.mark.asyncio
    async def test_exchange_code_for_token_success(self, config: Config) -> None:
        """Test successful token exchange."""
        auth_manager = AuthManager(config)

        mock_response_data = {
            "access_token": "new_access_token",
            "refresh_token": "new_refresh_token",
            "expires_in": 3600,
            "token_type": "Bearer",
            "scope": "read:profile read:recovery",
        }

        mock_session = create_mock_aiohttp_session(
            response_status=200,
            response_json=mock_response_data,
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            token = await auth_manager.exchange_code_for_token("test_code")

        assert token.access_token == "new_access_token"
        assert token.refresh_token == "new_refresh_token"
        assert token.expires_in == 3600
        assert token.scopes == ["read:profile", "read:recovery"]

    @pytest.mark.asyncio
    async def test_exchange_code_for_token_failure(self, config: Config) -> None:
        """Test token exchange failure."""
        auth_manager = AuthManager(config)

        mock_session = create_mock_aiohttp_session(
            response_status=400,
            response_text="Invalid code",
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            with pytest.raises(AuthenticationError, match="Failed to exchange code"):
                await auth_manager.exchange_code_for_token("invalid_code")

    @pytest.mark.asyncio
    async def test_refresh_token_success(self, config: Config) -> None:
        """Test successful token refresh."""
        auth_manager = AuthManager(config)

        old_token = OAuthToken(
            access_token="old_access",
            refresh_token="old_refresh",
            expires_in=3600,
        )

        mock_response_data = {
            "access_token": "new_access_token",
            "refresh_token": "new_refresh_token",
            "expires_in": 7200,
            "token_type": "Bearer",
        }

        mock_session = create_mock_aiohttp_session(
            response_status=200,
            response_json=mock_response_data,
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            new_token = await auth_manager.refresh_token(old_token)

        assert new_token.access_token == "new_access_token"
        assert new_token.refresh_token == "new_refresh_token"
        assert new_token.expires_in == 7200

    @pytest.mark.asyncio
    async def test_refresh_token_no_refresh_token(self, config: Config) -> None:
        """Test refresh fails when no refresh token available."""
        auth_manager = AuthManager(config)

        token = OAuthToken(access_token="access")  # No refresh token

        with pytest.raises(TokenRefreshError, match="No refresh token available"):
            await auth_manager.refresh_token(token)

    @pytest.mark.asyncio
    async def test_refresh_token_failure(self, config: Config) -> None:
        """Test token refresh failure."""
        auth_manager = AuthManager(config)

        old_token = OAuthToken(
            access_token="old_access",
            refresh_token="invalid_refresh",
        )

        mock_session = create_mock_aiohttp_session(
            response_status=401,
            response_text="Invalid refresh token",
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            with pytest.raises(TokenRefreshError, match="Failed to refresh token"):
                await auth_manager.refresh_token(old_token)

    def test_save_token(self, config: Config) -> None:
        """Test saving token through AuthManager."""
        auth_manager = AuthManager(config)
        token = OAuthToken(
            access_token="access",
            refresh_token="refresh",
        )

        auth_manager.save_token(token)

        assert config.token_file.exists()
        loaded = OAuthToken.load(config.token_file)
        assert loaded is not None
        assert loaded.access_token == "access"

    def test_load_token(self, config: Config) -> None:
        """Test loading token through AuthManager."""
        auth_manager = AuthManager(config)

        # Save a token first
        token = OAuthToken(
            access_token="saved_access",
            refresh_token="saved_refresh",
        )
        token.save(config.token_file)

        # Load it back
        loaded = auth_manager.load_token()

        assert loaded is not None
        assert loaded.access_token == "saved_access"
        assert loaded.refresh_token == "saved_refresh"

    def test_load_token_not_found(self, config: Config) -> None:
        """Test load_token returns None when no token exists."""
        auth_manager = AuthManager(config)
        loaded = auth_manager.load_token()
        assert loaded is None

    @pytest.mark.asyncio
    async def test_get_valid_token_returns_existing(self, config: Config) -> None:
        """Test get_valid_token returns existing valid token."""
        auth_manager = AuthManager(config)

        # Save a fresh token
        token = OAuthToken(
            access_token="valid_access",
            refresh_token="valid_refresh",
            expires_in=3600,
            created_at=datetime.now(timezone.utc),
        )
        token.save(config.token_file)

        result = await auth_manager.get_valid_token()

        assert result is not None
        assert result.access_token == "valid_access"

    @pytest.mark.asyncio
    async def test_get_valid_token_refreshes_expired(self, config: Config) -> None:
        """Test get_valid_token refreshes expired token."""
        auth_manager = AuthManager(config)

        # Save an expired token
        old_time = datetime.now(timezone.utc) - timedelta(hours=2)
        token = OAuthToken(
            access_token="expired_access",
            refresh_token="valid_refresh",
            expires_in=3600,
            created_at=old_time,
        )
        token.save(config.token_file)

        mock_response_data = {
            "access_token": "refreshed_access",
            "refresh_token": "new_refresh",
            "expires_in": 3600,
        }

        mock_session = create_mock_aiohttp_session(
            response_status=200,
            response_json=mock_response_data,
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            result = await auth_manager.get_valid_token()

        assert result is not None
        assert result.access_token == "refreshed_access"

    @pytest.mark.asyncio
    async def test_get_valid_token_force_refresh(self, config: Config) -> None:
        """Test get_valid_token with force_refresh=True."""
        auth_manager = AuthManager(config)

        # Save a fresh token
        token = OAuthToken(
            access_token="fresh_access",
            refresh_token="valid_refresh",
            expires_in=3600,
            created_at=datetime.now(timezone.utc),
        )
        token.save(config.token_file)

        mock_response_data = {
            "access_token": "force_refreshed_access",
            "refresh_token": "new_refresh",
            "expires_in": 3600,
        }

        mock_session = create_mock_aiohttp_session(
            response_status=200,
            response_json=mock_response_data,
        )

        with patch("whoop_sync.core.auth.aiohttp.ClientSession", mock_session):
            result = await auth_manager.get_valid_token(force_refresh=True)

        assert result is not None
        assert result.access_token == "force_refreshed_access"

    @pytest.mark.asyncio
    async def test_get_valid_token_no_token(self, config: Config) -> None:
        """Test get_valid_token returns None when no token exists."""
        auth_manager = AuthManager(config)
        result = await auth_manager.get_valid_token()
        assert result is None


# =============================================================================
# OAuthCallbackHandler Tests
# =============================================================================


class TestOAuthCallbackHandler:
    """Tests for the _OAuthCallbackHandler class."""

    def setup_method(self) -> None:
        """Reset handler state before each test."""
        _OAuthCallbackHandler.auth_code = None
        _OAuthCallbackHandler.error = None
        _OAuthCallbackHandler.error_description = None

    def test_handler_extracts_code(self) -> None:
        """Test handler extracts authorization code from callback."""
        # Create a mock request with the code parameter
        handler = _OAuthCallbackHandler.__new__(_OAuthCallbackHandler)
        handler.path = "/callback?code=test_auth_code&state=test_state"

        # Mock the response methods
        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()
        handler.wfile = MagicMock()

        handler.do_GET()

        assert _OAuthCallbackHandler.auth_code == "test_auth_code"
        assert _OAuthCallbackHandler.error is None

    def test_handler_extracts_error(self) -> None:
        """Test handler extracts error from callback."""
        handler = _OAuthCallbackHandler.__new__(_OAuthCallbackHandler)
        handler.path = "/callback?error=access_denied&error_description=User%20denied"

        handler.send_response = MagicMock()
        handler.send_header = MagicMock()
        handler.end_headers = MagicMock()
        handler.wfile = MagicMock()

        handler.do_GET()

        assert _OAuthCallbackHandler.error == "access_denied"
        assert _OAuthCallbackHandler.error_description == "User denied"
        assert _OAuthCallbackHandler.auth_code is None

    def test_handler_404_on_wrong_path(self) -> None:
        """Test handler returns 404 for non-callback paths."""
        handler = _OAuthCallbackHandler.__new__(_OAuthCallbackHandler)
        handler.path = "/wrong_path"

        handler.send_error = MagicMock()

        handler.do_GET()

        handler.send_error.assert_called_once_with(404, "Not Found")


# =============================================================================
# Integration Tests
# =============================================================================


class TestAuthIntegration:
    """Integration tests for the auth module."""

    @pytest.fixture
    def config(self, tmp_path: Path) -> Config:
        """Create a test config."""
        return Config(
            profile_path=tmp_path,
            client_id="test_client_id",
            client_secret="test_client_secret",
            redirect_uri="http://localhost:18350/callback",
        )

    def test_token_roundtrip(self, tmp_path: Path) -> None:
        """Test token save and load roundtrip."""
        token_file = tmp_path / "token.json"

        original = OAuthToken(
            access_token="roundtrip_access",
            refresh_token="roundtrip_refresh",
            expires_in=7200,
            token_type="Bearer",
            scopes=["read:profile", "read:recovery"],
        )

        original.save(token_file)
        loaded = OAuthToken.load(token_file)

        assert loaded is not None
        assert loaded.access_token == original.access_token
        assert loaded.refresh_token == original.refresh_token
        assert loaded.expires_in == original.expires_in
        assert loaded.token_type == original.token_type
        assert loaded.scopes == original.scopes
        # created_at will have slight difference due to serialization

    def test_auth_manager_workflow(self, config: Config) -> None:
        """Test AuthManager save/load workflow."""
        auth_manager = AuthManager(config)

        # Create and save a token
        token = OAuthToken(
            access_token="workflow_access",
            refresh_token="workflow_refresh",
        )
        auth_manager.save_token(token)

        # Create new AuthManager and load
        new_auth_manager = AuthManager(config)
        loaded = new_auth_manager.load_token()

        assert loaded is not None
        assert loaded.access_token == "workflow_access"
        assert loaded.refresh_token == "workflow_refresh"
