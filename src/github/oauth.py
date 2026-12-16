"""GitHub OAuth implementation.

Supports two flows:
1. Authorization Code Flow (for web/desktop)
2. Device Flow (for mobile devices - primary method)

Reference: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

import httpx


@dataclass
class DeviceCodeResponse:
    """Response from GitHub Device Flow initiation."""

    device_code: str = field(repr=False)
    user_code: str = field(repr=False)
    verification_uri: str
    expires_in: int
    interval: int  # Minimum polling interval in seconds


@dataclass
class TokenResponse:
    """GitHub OAuth token response."""

    access_token: str = field(repr=False)
    token_type: str
    scope: str


class GitHubOAuthError(Exception):
    """GitHub OAuth error."""


class GitHubOAuth:
    """GitHub OAuth client supporting Device Flow.

    Usage:
        oauth = GitHubOAuth(client_id="your_client_id")

        # Start device flow
        device = oauth.device_flow_start()
        print(f"Go to {device.verification_uri} and enter: {device.user_code}")

        # Poll for authorization
        token = oauth.device_flow_poll(device.device_code, device.interval, device.expires_in)
    """

    # GitHub API endpoints
    DEVICE_CODE_URL = "https://github.com/login/device/code"
    TOKEN_URL = "https://github.com/login/oauth/access_token"
    AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
    API_BASE = "https://api.github.com"

    DEFAULT_SCOPES = ("read:user", "user:email")

    def __init__(
        self,
        client_id: str,
        client_secret: str | None = None,
    ):
        """Initialize GitHub OAuth client.

        Args:
            client_id: GitHub OAuth App client ID.
            client_secret: Used only for the authorization code flow.
        """
        self.client_id = client_id
        self.client_secret = client_secret

    def device_flow_start(
        self,
        scopes: list[str] | None = None,
    ) -> DeviceCodeResponse:
        """Start the GitHub Device Flow.

        Args:
            scopes: OAuth scopes to request (default: read:user, user:email).

        Returns:
            DeviceCodeResponse with user_code and verification_uri.
        """
        with httpx.Client() as client:
            resp = client.post(self.DEVICE_CODE_URL, **self._device_request(scopes))
        return self._parse_device(resp)

    async def device_flow_start_async(self) -> DeviceCodeResponse:
        async with httpx.AsyncClient() as client:
            resp = await client.post(self.DEVICE_CODE_URL, **self._device_request())
        return self._parse_device(resp)

    def _device_request(self, scopes: list[str] | None = None) -> dict:
        return {
            "headers": {"Accept": "application/json"},
            "data": {"client_id": self.client_id, "scope": " ".join(scopes or self.DEFAULT_SCOPES)},
        }

    @staticmethod
    def _parse_device(resp: httpx.Response) -> DeviceCodeResponse:
        if resp.status_code != 200:
            raise GitHubOAuthError(f"Device flow start failed: {resp.status_code}")

        result = resp.json()

        if "error" in result:
            raise GitHubOAuthError(
                f"GitHub error: {result.get('error_description', result['error'])}"
            )

        return DeviceCodeResponse(
            device_code=result["device_code"],
            user_code=result["user_code"],
            verification_uri=result["verification_uri"],
            expires_in=result["expires_in"],
            interval=result.get("interval", 5),
        )

    def device_flow_poll(
        self,
        device_code: str,
        interval: int = 5,
        timeout: int = 900,
    ) -> TokenResponse:
        """Poll GitHub for the Device Flow authorization result.

        Args:
            device_code: The device_code from device_flow_start().
            interval: Minimum polling interval in seconds.
            timeout: Maximum time to wait in seconds.

        Returns:
            TokenResponse with the access token.

        Raises:
            GitHubOAuthError: If authorization fails or times out.
        """
        deadline = time.monotonic() + timeout
        with httpx.Client() as client:
            while True:
                time.sleep(self._poll_delay(deadline, interval))
                self._poll_delay(deadline, 0)
                resp = client.post(self.TOKEN_URL, **self._token_request(device_code))
                result = self._parse_poll(resp, interval)
                if isinstance(result, TokenResponse):
                    return result
                interval = result

    async def device_flow_poll_async(self, device: DeviceCodeResponse) -> TokenResponse:
        """Allow cancellation both while waiting and during HTTP requests."""
        deadline = time.monotonic() + device.expires_in
        interval = device.interval
        async with httpx.AsyncClient() as client:
            while True:
                await asyncio.sleep(self._poll_delay(deadline, interval))
                self._poll_delay(deadline, 0)
                resp = await client.post(self.TOKEN_URL, **self._token_request(device.device_code))
                result = self._parse_poll(resp, interval)
                if isinstance(result, TokenResponse):
                    return result
                interval = result

    @staticmethod
    def _poll_delay(deadline: float, interval: int) -> int:
        if time.monotonic() + interval >= deadline:
            raise GitHubOAuthError("Device flow timed out waiting for authorization")
        return interval

    def _token_request(self, device_code: str) -> dict:
        data = {
            "client_id": self.client_id,
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        }
        return {"headers": {"Accept": "application/json"}, "data": data}

    @staticmethod
    def _parse_poll(resp: httpx.Response, interval: int) -> TokenResponse | int:
        """Return the access token or the delay before the next poll."""
        result = resp.json()
        if resp.status_code == 200 and "access_token" in result:
            return TokenResponse(
                access_token=result["access_token"],
                token_type=result.get("token_type", "bearer"),
                scope=result.get("scope", ""),
            )
        error = result.get("error", "")
        if error == "authorization_pending":
            return interval
        if error == "slow_down":
            return max(interval + 5, result.get("interval", 0))
        if error == "expired_token":
            raise GitHubOAuthError("Device code expired. Please restart the authorization flow.")
        if error == "access_denied":
            raise GitHubOAuthError("User denied the authorization request.")
        raise GitHubOAuthError(f"Unexpected error: {error}")

    def get_authorization_url(
        self,
        scopes: list[str] | None = None,
        state: str | None = None,
        redirect_uri: str | None = None,
    ) -> str:
        """Generate the Authorization Code Flow URL.

        Args:
            scopes: OAuth scopes to request.
            state: Random state string for CSRF protection.
            redirect_uri: Redirect URI after authorization.

        Returns:
            Authorization URL string to open in a browser.
        """
        scopes = scopes or self.DEFAULT_SCOPES

        params = {
            "client_id": self.client_id,
            "scope": " ".join(scopes),
        }

        if state:
            params["state"] = state
        if redirect_uri:
            params["redirect_uri"] = redirect_uri

        query = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.AUTHORIZE_URL}?{query}"

    def exchange_code(self, code: str, redirect_uri: str | None = None) -> TokenResponse:
        """Exchange an authorization code for an access token.

        Args:
            code: The authorization code from the redirect.
            redirect_uri: Must match the redirect_uri used in the authorization URL.

        Returns:
            TokenResponse with the access token.

        Raises:
            GitHubOAuthError: If the exchange fails.
        """
        if not self.client_secret:
            raise GitHubOAuthError("Client secret required for Authorization Code Flow")

        headers = {"Accept": "application/json"}
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
        }

        if redirect_uri:
            data["redirect_uri"] = redirect_uri

        with httpx.Client() as client:
            resp = client.post(self.TOKEN_URL, headers=headers, data=data)

        result = resp.json()

        if "error" in result:
            raise GitHubOAuthError(
                f"Code exchange failed: {result.get('error_description', result['error'])}"
            )

        return TokenResponse(
            access_token=result["access_token"],
            token_type=result.get("token_type", "bearer"),
            scope=result.get("scope", ""),
        )
