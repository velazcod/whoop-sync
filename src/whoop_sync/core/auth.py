"""OAuth2 authentication module for whoop-sync.

This module provides OAuth2 authentication flow with a local HTTP server
to automatically capture the redirect callback from WHOOP's authorization server.

Components:
- OAuthToken: Pydantic model for token persistence
- OAuthServer: Local HTTP server for OAuth callback capture
- AuthManager: Orchestrates the OAuth2 flow
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
from pydantic import BaseModel, Field

from whoop_sync.core.config import Config

logger = logging.getLogger(__name__)


# =============================================================================
# Constants
# =============================================================================

# WHOOP OAuth2 endpoints
AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"

# Default OAuth2 scopes for WHOOP API
DEFAULT_SCOPES: list[str] = [
    "offline",  # Required for refresh tokens
    "read:recovery",
    "read:cycles",
    "read:sleep",
    "read:workout",
    "read:profile",
    "read:body_measurement",
]

# Default port for local OAuth server
DEFAULT_OAUTH_PORT = 8338

# Token expiry buffer (refresh token before it expires)
TOKEN_EXPIRY_BUFFER_SECONDS = 60


# =============================================================================
# Exceptions
# =============================================================================


class AuthenticationError(Exception):
    """Raised when authentication fails."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.details = details or {}


class TokenRefreshError(AuthenticationError):
    """Raised when token refresh fails."""

    pass


class OAuthCallbackError(AuthenticationError):
    """Raised when OAuth callback fails."""

    pass


# =============================================================================
# Token Model
# =============================================================================


class OAuthToken(BaseModel):
    """OAuth2 token information for WHOOP API.

    This model handles token persistence and expiration checking.
    Tokens are stored in oauth_token.json in the profile directory.

    Attributes:
        access_token: OAuth2 access token for API requests.
        refresh_token: OAuth2 refresh token for obtaining new access tokens.
        expires_in: Token validity duration in seconds (from time of creation).
        token_type: Token type (typically "Bearer").
        scopes: List of OAuth2 scopes granted to this token.
        created_at: UTC timestamp when the token was created/refreshed.
    """

    access_token: str
    refresh_token: str | None = None
    expires_in: int = 3600
    token_type: str = "Bearer"
    scopes: list[str] = Field(default_factory=lambda: DEFAULT_SCOPES.copy())
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def expires_at(self) -> datetime:
        """Get the expiration time of the token."""
        return self.created_at + timedelta(seconds=self.expires_in)

    @property
    def is_expired(self) -> bool:
        """Check if the token has expired (with buffer).

        Returns True if the token will expire within TOKEN_EXPIRY_BUFFER_SECONDS.
        """
        now = datetime.now(timezone.utc)
        expiry_with_buffer = self.expires_at - timedelta(seconds=TOKEN_EXPIRY_BUFFER_SECONDS)
        return now >= expiry_with_buffer

    @property
    def time_until_expiry(self) -> timedelta:
        """Get time remaining until token expires."""
        return self.expires_at - datetime.now(timezone.utc)

    def to_whoopy_token(self) -> Any:
        """Convert to whoopy TokenInfo format for compatibility.

        Returns:
            whoopy.utils.TokenInfo instance
        """
        from whoopy.utils import TokenInfo

        return TokenInfo(
            access_token=self.access_token,
            expires_in=self.expires_in,
            refresh_token=self.refresh_token,
            scopes=self.scopes,
            token_type=self.token_type,
            created_at=self.created_at,
        )

    @classmethod
    def from_whoopy_token(cls, token: Any) -> OAuthToken:
        """Create OAuthToken from whoopy TokenInfo.

        Args:
            token: whoopy.utils.TokenInfo instance

        Returns:
            OAuthToken instance
        """
        return cls(
            access_token=token.access_token,
            refresh_token=token.refresh_token,
            expires_in=token.expires_in,
            token_type=token.token_type,
            scopes=token.scopes,
            created_at=token.created_at or datetime.now(timezone.utc),
        )

    def save(self, path: Path) -> None:
        """Save token to a JSON file.

        Args:
            path: Path to the token file.
        """
        # Ensure parent directory exists
        path.parent.mkdir(parents=True, exist_ok=True)

        # Serialize with ISO format for datetime
        data = self.model_dump()
        data["created_at"] = self.created_at.isoformat()

        with open(path, "w") as f:
            json.dump(data, f, indent=2)

        logger.debug(f"Token saved to {path}")

    @classmethod
    def load(cls, path: Path) -> OAuthToken | None:
        """Load token from a JSON file.

        Args:
            path: Path to the token file.

        Returns:
            OAuthToken if file exists and is valid, None otherwise.
        """
        if not path.exists():
            logger.debug(f"Token file not found: {path}")
            return None

        try:
            with open(path) as f:
                data = json.load(f)

            # Parse ISO format datetime
            if "created_at" in data and isinstance(data["created_at"], str):
                data["created_at"] = datetime.fromisoformat(data["created_at"])

            return cls(**data)
        except (json.JSONDecodeError, KeyError, ValueError, TypeError) as e:
            logger.warning(f"Failed to load token from {path}: {e}")
            return None


# =============================================================================
# OAuth Callback Server
# =============================================================================


class _OAuthCallbackHandler(BaseHTTPRequestHandler):
    """HTTP request handler for OAuth2 callback."""

    # Class variable to store the authorization code
    auth_code: str | None = None
    error: str | None = None
    error_description: str | None = None

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default logging."""
        pass

    def do_GET(self) -> None:
        """Handle GET request (OAuth callback)."""
        parsed_path = urlparse(self.path)

        if parsed_path.path != "/callback":
            self.send_error(404, "Not Found")
            return

        query_params = parse_qs(parsed_path.query)

        # Check for error response
        if "error" in query_params:
            _OAuthCallbackHandler.error = query_params["error"][0]
            _OAuthCallbackHandler.error_description = query_params.get(
                "error_description", ["Unknown error"]
            )[0]
            self._send_error_response()
            return

        # Extract authorization code
        if "code" in query_params:
            _OAuthCallbackHandler.auth_code = query_params["code"][0]
            self._send_success_response()
        else:
            _OAuthCallbackHandler.error = "missing_code"
            _OAuthCallbackHandler.error_description = "No authorization code in callback"
            self._send_error_response()

    def _send_success_response(self) -> None:
        """Send success HTML response."""
        self.send_response(200)
        self.send_header("Content-type", "text/html")
        self.end_headers()

        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <title>WHOOP Authorization Successful</title>
            <style>
                body {
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
                    color: #fff;
                }
                .container {
                    text-align: center;
                    padding: 40px;
                    background: rgba(255,255,255,0.1);
                    border-radius: 16px;
                    backdrop-filter: blur(10px);
                }
                h1 { color: #00d9ff; margin-bottom: 20px; }
                p { color: #ccc; }
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Authorization Successful!</h1>
                <p>You can close this window and return to the terminal.</p>
            </div>
        </body>
        </html>
        """
        self.wfile.write(html.encode())

    def _send_error_response(self) -> None:
        """Send error HTML response."""
        self.send_response(400)
        self.send_header("Content-type", "text/html")
        self.end_headers()

        error = _OAuthCallbackHandler.error or "unknown_error"
        description = _OAuthCallbackHandler.error_description or "An error occurred"

        html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <title>WHOOP Authorization Failed</title>
            <style>
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    display: flex;
                    justify-content: center;
                    align-items: center;
                    height: 100vh;
                    margin: 0;
                    background: linear-gradient(135deg, #2e1a1a 0%, #3e1621 100%);
                    color: #fff;
                }}
                .container {{
                    text-align: center;
                    padding: 40px;
                    background: rgba(255,255,255,0.1);
                    border-radius: 16px;
                    backdrop-filter: blur(10px);
                }}
                h1 {{ color: #ff4444; margin-bottom: 20px; }}
                p {{ color: #ccc; }}
                .error-code {{ font-family: monospace; color: #ff6b6b; }}
            </style>
        </head>
        <body>
            <div class="container">
                <h1>Authorization Failed</h1>
                <p class="error-code">{error}</p>
                <p>{description}</p>
            </div>
        </body>
        </html>
        """
        self.wfile.write(html.encode())


class OAuthServer:
    """Local HTTP server for capturing OAuth2 callback.

    This server listens on a specified port and waits for the OAuth2
    authorization callback from WHOOP's server. Once the callback is
    received, it extracts the authorization code.

    Example:
        server = OAuthServer(port=8338)
        code = server.wait_for_callback(timeout=300)
    """

    DEFAULT_PORT: ClassVar[int] = DEFAULT_OAUTH_PORT

    def __init__(self, port: int = DEFAULT_OAUTH_PORT) -> None:
        """Initialize the OAuth server.

        Args:
            port: Port to listen on (default: 8338).
        """
        self.port = port
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._shutdown_event = threading.Event()

    @property
    def callback_url(self) -> str:
        """Get the callback URL for this server."""
        return f"http://localhost:{self.port}/callback"

    def start(self) -> None:
        """Start the OAuth server in a background thread."""
        if self._server is not None:
            raise RuntimeError("Server already running")

        # Reset handler state
        _OAuthCallbackHandler.auth_code = None
        _OAuthCallbackHandler.error = None
        _OAuthCallbackHandler.error_description = None

        self._shutdown_event.clear()
        self._server = HTTPServer(("localhost", self.port), _OAuthCallbackHandler)
        self._server.timeout = 1  # Check shutdown event every second

        def serve() -> None:
            while not self._shutdown_event.is_set():
                self._server.handle_request()  # type: ignore[union-attr]
                # Check if we got a response
                if _OAuthCallbackHandler.auth_code or _OAuthCallbackHandler.error:
                    break

        self._thread = threading.Thread(target=serve, daemon=True)
        self._thread.start()
        logger.debug(f"OAuth server started on port {self.port}")

    def stop(self) -> None:
        """Stop the OAuth server."""
        self._shutdown_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._server is not None:
            self._server.server_close()
            self._server = None
        logger.debug("OAuth server stopped")

    def wait_for_callback(self, timeout: float = 300) -> str:
        """Wait for the OAuth callback and return the authorization code.

        Args:
            timeout: Maximum time to wait in seconds (default: 5 minutes).

        Returns:
            The authorization code from the callback.

        Raises:
            OAuthCallbackError: If callback fails or times out.
        """
        if self._thread is None:
            self.start()

        start_time = datetime.now()
        while (datetime.now() - start_time).total_seconds() < timeout:
            if _OAuthCallbackHandler.auth_code:
                code = _OAuthCallbackHandler.auth_code
                self.stop()
                return code

            if _OAuthCallbackHandler.error:
                error = _OAuthCallbackHandler.error
                description = _OAuthCallbackHandler.error_description
                self.stop()
                raise OAuthCallbackError(
                    f"OAuth callback error: {error}",
                    details={"error": error, "error_description": description},
                )

            # Small sleep to avoid busy waiting
            threading.Event().wait(0.1)

        self.stop()
        raise OAuthCallbackError(
            "OAuth callback timed out",
            details={"timeout_seconds": timeout},
        )

    def __enter__(self) -> OAuthServer:
        """Context manager entry."""
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Context manager exit."""
        self.stop()


# =============================================================================
# Auth Manager
# =============================================================================


class AuthManager:
    """Manages OAuth2 authentication flow for WHOOP API.

    This class orchestrates the complete OAuth2 flow:
    1. Generate authorization URL
    2. Start local server for callback
    3. Open browser for user authorization
    4. Capture callback with authorization code
    5. Exchange code for tokens
    6. Save/load tokens from profile directory

    Example:
        config = get_config(client_id="...", client_secret="...")
        auth_manager = AuthManager(config)

        # Perform initial authentication
        token = await auth_manager.authenticate()

        # Later, refresh the token if needed
        if token.is_expired:
            token = await auth_manager.refresh_token(token)
    """

    def __init__(self, config: Config) -> None:
        """Initialize the AuthManager.

        Args:
            config: Configuration containing OAuth credentials and paths.

        Raises:
            ValueError: If config is missing required OAuth credentials.
        """
        if not config.client_id or not config.client_secret:
            raise ValueError(
                "OAuth credentials required. Set WHOOP_CLIENT_ID and WHOOP_CLIENT_SECRET "
                "environment variables or configure via config.json"
            )

        self.config = config
        self._scopes = DEFAULT_SCOPES.copy()

    @property
    def client_id(self) -> str:
        """Get the OAuth client ID."""
        return self.config.client_id  # type: ignore[return-value]

    @property
    def client_secret(self) -> str:
        """Get the OAuth client secret."""
        return self.config.client_secret  # type: ignore[return-value]

    @property
    def redirect_uri(self) -> str:
        """Get the OAuth redirect URI."""
        return self.config.redirect_uri

    @property
    def scopes(self) -> list[str]:
        """Get the OAuth scopes."""
        return self._scopes

    def get_authorization_url(self, state: str | None = None) -> str:
        """Generate the OAuth2 authorization URL.

        Args:
            state: Optional state parameter for CSRF protection.

        Returns:
            The authorization URL to redirect the user to.
        """
        import uuid

        if state is None:
            state = str(uuid.uuid4())

        params = {
            "response_type": "code",
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": " ".join(self.scopes),
            "state": state,
        }

        return f"{AUTH_URL}?{urlencode(params)}"

    async def exchange_code_for_token(self, code: str) -> OAuthToken:
        """Exchange authorization code for access token.

        Args:
            code: The authorization code from the OAuth callback.

        Returns:
            OAuthToken containing access and refresh tokens.

        Raises:
            AuthenticationError: If token exchange fails.
        """
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "redirect_uri": self.redirect_uri,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(TOKEN_URL, data=data) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise AuthenticationError(
                        f"Failed to exchange code for token: {response.status}",
                        details={"status": response.status, "response": error_text},
                    )

                token_data = await response.json()

        # Parse scopes from response
        scopes = token_data.get("scope", "").split() if token_data.get("scope") else self.scopes

        return OAuthToken(
            access_token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token"),
            expires_in=token_data.get("expires_in", 3600),
            token_type=token_data.get("token_type", "Bearer"),
            scopes=scopes,
            created_at=datetime.now(timezone.utc),
        )

    async def refresh_token(self, token: OAuthToken) -> OAuthToken:
        """Refresh an expired access token.

        Args:
            token: The current token with a valid refresh_token.

        Returns:
            New OAuthToken with refreshed access token.

        Raises:
            TokenRefreshError: If refresh fails or no refresh token available.
        """
        if not token.refresh_token:
            raise TokenRefreshError(
                "No refresh token available",
                details={"has_refresh_token": False},
            )

        data = {
            "grant_type": "refresh_token",
            "refresh_token": token.refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(TOKEN_URL, data=data) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise TokenRefreshError(
                        f"Failed to refresh token: {response.status}",
                        details={"status": response.status, "response": error_text},
                    )

                token_data = await response.json()

        # Parse scopes from response, fallback to existing scopes
        scopes = token_data.get("scope", "").split() if token_data.get("scope") else token.scopes

        return OAuthToken(
            access_token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token", token.refresh_token),
            expires_in=token_data.get("expires_in", 3600),
            token_type=token_data.get("token_type", "Bearer"),
            scopes=scopes,
            created_at=datetime.now(timezone.utc),
        )

    async def authenticate(
        self,
        open_browser: bool = True,
        timeout: float = 300,
        save_token: bool = True,
    ) -> OAuthToken:
        """Perform the complete OAuth2 authentication flow.

        This method:
        1. Starts a local HTTP server to capture the callback
        2. Generates the authorization URL
        3. Opens the browser (if requested) for user authorization
        4. Waits for the callback with the authorization code
        5. Exchanges the code for tokens
        6. Optionally saves the token to the profile directory

        Args:
            open_browser: Whether to automatically open the browser (default: True).
            timeout: Maximum time to wait for callback in seconds (default: 5 minutes).
            save_token: Whether to save the token to the profile directory (default: True).

        Returns:
            OAuthToken containing access and refresh tokens.

        Raises:
            AuthenticationError: If authentication fails.
            OAuthCallbackError: If callback fails or times out.
        """
        # Ensure redirect URI matches our server
        parsed = urlparse(self.redirect_uri)
        port = parsed.port or DEFAULT_OAUTH_PORT

        # Start OAuth callback server
        with OAuthServer(port=port) as server:
            # Generate and display authorization URL
            auth_url = self.get_authorization_url()

            if open_browser:
                logger.info("Opening browser for WHOOP authorization...")
                print(f"\nOpening browser for WHOOP authorization...")
                print(f"If the browser doesn't open, visit: {auth_url}\n")
                webbrowser.open(auth_url)
            else:
                print(f"\nVisit this URL to authorize: {auth_url}\n")

            # Wait for callback
            logger.info("Waiting for OAuth callback...")
            code = server.wait_for_callback(timeout=timeout)

        # Exchange code for token
        logger.info("Exchanging authorization code for token...")
        token = await self.exchange_code_for_token(code)

        # Save token if requested
        if save_token:
            self.save_token(token)

        logger.info("Authentication successful!")
        return token

    def save_token(self, token: OAuthToken) -> None:
        """Save token to the profile directory.

        Args:
            token: The token to save.
        """
        self.config.ensure_profile_dir()
        token.save(self.config.token_file)
        logger.debug(f"Token saved to {self.config.token_file}")

    def load_token(self) -> OAuthToken | None:
        """Load token from the profile directory.

        Returns:
            OAuthToken if found and valid, None otherwise.
        """
        return OAuthToken.load(self.config.token_file)

    async def get_valid_token(self, force_refresh: bool = False) -> OAuthToken | None:
        """Get a valid token, refreshing if necessary.

        This method attempts to:
        1. Load existing token from profile directory
        2. If token is expired (or force_refresh is True), refresh it
        3. Save the refreshed token

        Args:
            force_refresh: Force token refresh even if not expired.

        Returns:
            Valid OAuthToken, or None if no token exists.

        Raises:
            TokenRefreshError: If refresh fails.
        """
        token = self.load_token()

        if token is None:
            return None

        if force_refresh or token.is_expired:
            logger.info("Token expired or force refresh requested, refreshing...")
            token = await self.refresh_token(token)
            self.save_token(token)

        return token


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Constants
    "AUTH_URL",
    "TOKEN_URL",
    "DEFAULT_SCOPES",
    "DEFAULT_OAUTH_PORT",
    # Exceptions
    "AuthenticationError",
    "TokenRefreshError",
    "OAuthCallbackError",
    # Models
    "OAuthToken",
    # Server
    "OAuthServer",
    # Manager
    "AuthManager",
]
