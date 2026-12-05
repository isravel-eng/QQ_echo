"""Optional direct Adaption MCP OAuth 2.1 client with PKCE S256 and encrypted token storage.

Strict authentication separation:
- Disabled by default (`ADAPTION_MCP_OAUTH_ENABLED=false`).
- MCP OAuth tokens are EXCLUSIVELY for `ADAPTION_MCP_SERVER_URL` (`https://api.prod.adaptionlabs.ai/api/v1/mcp`).
- NEVER passed to `AdaptionProvider` or the Adaption Responses API (`ADAPTION_API_KEY` only).
- Does NOT assume Dynamic Client Registration (requires pre-registered `ADAPTION_MCP_CLIENT_ID`
  or an HTTPS Client ID Metadata Document URL).
- Keeps PKCE `code_verifier`, `state`, and encrypted tokens strictly backend-side; never exposes
  raw tokens in API responses or logs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken

from backend.app.config import Settings

logger = logging.getLogger("echo.oauth.adaption_mcp")

DEFAULT_MCP_SERVER_URL = "https://api.prod.adaptionlabs.ai/api/v1/mcp"
DEFAULT_PROTECTED_RESOURCE_URL = "https://api.prod.adaptionlabs.ai/.well-known/oauth-protected-resource/api/v1/mcp"
DEFAULT_AUTH_SERVER_METADATA_URL = "https://api.prod.adaptionlabs.ai/.well-known/oauth-authorization-server"
MIN_SCOPE = "adaption-mcp:read"
ALLOWED_SCOPES = frozenset({"adaption-mcp:read", "adaption-mcp:write"})
PENDING_STATE_TTL_SECONDS = 600
TOKEN_EXPIRY_SKEW_SECONDS = 30


class MCPOAuthError(Exception):
    """Base error for optional Adaption MCP OAuth 2.1 operations."""


class MCPOAuthDisabledError(MCPOAuthError):
    """Raised when ADAPTION_MCP_OAUTH_ENABLED is false."""


class MCPOAuthConfigError(MCPOAuthError):
    """Raised when MCP OAuth configuration violates OAuth 2.1 or HTTPS requirements."""


class MCPOAuthSecurityError(MCPOAuthError):
    """Raised on state mismatch, replay, issuer mismatch, redirect URI mismatch, or audience violation."""


class MCPOAuthReauthRequiredError(MCPOAuthError):
    """Raised when stored credentials are missing, expired without refresh, or revoked."""


@dataclass(frozen=True)
class OAuthDiscoveryMetadata:
    resource: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    revocation_endpoint: str
    scopes_supported: tuple[str, ...]
    code_challenge_methods_supported: tuple[str, ...]
    client_id_metadata_document_supported: bool
    authorization_response_iss_parameter_supported: bool


@dataclass(frozen=True)
class PendingOAuthTransaction:
    state: str
    code_verifier: str
    organization_id: UUID
    user_id: UUID
    redirect_uri: str
    scope: str
    resource: str
    issuer: str
    token_endpoint: str
    revocation_endpoint: str
    created_at: float


@dataclass
class MCPTokenBundle:
    """In-memory decrypted token bundle (repr redacts all secret values)."""

    access_token: str = field(repr=False)
    refresh_token: str | None = field(default=None, repr=False)
    token_type: str = "Bearer"
    scope: str = MIN_SCOPE
    expires_at: float = 0.0
    resource: str = DEFAULT_MCP_SERVER_URL
    issuer: str = "https://api.prod.adaptionlabs.ai"
    token_endpoint: str = "https://api.prod.adaptionlabs.ai/api/v1/oauth/token"
    revocation_endpoint: str = "https://api.prod.adaptionlabs.ai/api/v1/oauth/revoke"

    def is_expired(self, *, now: float | None = None, skew_seconds: int = TOKEN_EXPIRY_SKEW_SECONDS) -> bool:
        current = time.time() if now is None else now
        return current >= (self.expires_at - skew_seconds)


def _base64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> tuple[str, str]:
    """Generate RFC 7636 PKCE `(code_verifier, code_challenge)` using S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = _base64url_nopad(digest)
    return verifier, challenge


def _validate_https_or_localhost(url: str, *, label: str, allow_localhost_http: bool = True) -> str:
    cleaned = (url or "").strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme == "https" and parsed.netloc:
        return cleaned
    if allow_localhost_http and parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}:
        return cleaned
    raise MCPOAuthConfigError(f"{label} must use HTTPS outside localhost development (got '{cleaned}').")


def _derive_fernet(secret_material: str) -> Fernet:
    """Derive a valid 32-byte Fernet key from configured secret material."""
    raw = secret_material.strip().encode("utf-8")
    if len(raw) < 16:
        raise MCPOAuthConfigError("MCP token encryption key must be at least 16 bytes.")
    try:
        # If caller supplied an already-valid Fernet key, use it directly.
        return Fernet(raw)
    except Exception:
        derived = base64.urlsafe_b64encode(hashlib.sha256(b"echo-mcp-oauth-v1:" + raw).digest())
        return Fernet(derived)


class EncryptedMCPTokenStore:
    """Thread-safe encrypted credential store keyed by `(organization_id, user_id)`.

    All stored entries are Fernet-encrypted (AES-128-CBC + HMAC-SHA256) bytes so plaintext
    access/refresh tokens are never retained at rest.
    """

    def __init__(self, encryption_secret: str) -> None:
        self._fernet = _derive_fernet(encryption_secret)
        self._lock = threading.Lock()
        self._ciphertexts: dict[tuple[UUID, UUID], bytes] = {}

    def put(self, *, organization_id: UUID, user_id: UUID, bundle: MCPTokenBundle) -> bytes:
        payload = json.dumps(
            {
                "access_token": bundle.access_token,
                "refresh_token": bundle.refresh_token,
                "token_type": bundle.token_type,
                "scope": bundle.scope,
                "expires_at": bundle.expires_at,
                "resource": bundle.resource,
                "issuer": bundle.issuer,
                "token_endpoint": bundle.token_endpoint,
                "revocation_endpoint": bundle.revocation_endpoint,
            }
        ).encode("utf-8")
        token = self._fernet.encrypt(payload)
        with self._lock:
            self._ciphertexts[(organization_id, user_id)] = token
        return token

    def get(self, *, organization_id: UUID, user_id: UUID) -> MCPTokenBundle | None:
        with self._lock:
            blob = self._ciphertexts.get((organization_id, user_id))
        if blob is None:
            return None
        try:
            raw = self._fernet.decrypt(blob)
            data = json.loads(raw.decode("utf-8"))
            return MCPTokenBundle(**data)
        except (InvalidToken, ValueError, TypeError) as exc:
            self.delete(organization_id=organization_id, user_id=user_id)
            raise MCPOAuthReauthRequiredError("Stored encrypted MCP OAuth credentials could not be decrypted.") from exc

    def raw_ciphertext(self, *, organization_id: UUID, user_id: UUID) -> bytes | None:
        with self._lock:
            return self._ciphertexts.get((organization_id, user_id))

    def delete(self, *, organization_id: UUID, user_id: UUID) -> None:
        with self._lock:
            self._ciphertexts.pop((organization_id, user_id), None)


class AdaptionMCPOAuthClient:
    """OAuth 2.1 + PKCE S256 client strictly scoped to Adaption's MCP resource server."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        token_store: EncryptedMCPTokenStore | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        enc_secret = settings.adaption_mcp_token_encryption_key or settings.jwt_secret_key
        self._store = token_store or EncryptedMCPTokenStore(enc_secret)
        self._pending_lock = threading.Lock()
        self._pending: dict[str, PendingOAuthTransaction] = {}

    def _require_enabled(self) -> None:
        if not self._settings.adaption_mcp_oauth_enabled:
            raise MCPOAuthDisabledError(
                "Direct Adaption MCP OAuth 2.1 is disabled (ADAPTION_MCP_OAUTH_ENABLED=false). "
                "Project Echo uses Adaption's managed GitHub OAuth connector through the Stack by default."
            )

    def _validate_client_config(self) -> tuple[str, str | None, str, str]:
        self._require_enabled()
        server_url = _validate_https_or_localhost(
            self._settings.adaption_mcp_server_url,
            label="ADAPTION_MCP_SERVER_URL",
            allow_localhost_http=False,
        )
        redirect_uri = _validate_https_or_localhost(
            self._settings.adaption_mcp_redirect_uri,
            label="ADAPTION_MCP_REDIRECT_URI",
            allow_localhost_http=True,
        )
        client_id = (self._settings.adaption_mcp_client_id or "").strip()
        if not client_id:
            raise MCPOAuthConfigError(
                "ADAPTION_MCP_CLIENT_ID is required when ADAPTION_MCP_OAUTH_ENABLED=true. "
                "Adaption does not support dynamic client registration: configure a pre-registered "
                "client ID or an HTTPS Client ID Metadata Document URL."
            )
        if client_id.startswith("http://"):
            raise MCPOAuthConfigError("Client ID Metadata Document URL must use HTTPS.")
        client_secret = (self._settings.adaption_mcp_client_secret or "").strip() or None
        return client_id, client_secret, redirect_uri, server_url

    def _get_http(self) -> tuple[httpx.Client, bool]:
        if self._http_client is not None:
            return self._http_client, False
        return httpx.Client(timeout=15.0), True

    def discover_metadata(self, *, server_url: str | None = None) -> OAuthDiscoveryMetadata:
        """Discover RFC 9728 protected-resource and RFC 8414 authorization-server metadata."""
        mcp_url = _validate_https_or_localhost(
            server_url or self._settings.adaption_mcp_server_url,
            label="ADAPTION_MCP_SERVER_URL",
            allow_localhost_http=False,
        )
        parsed = urlsplit(mcp_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        pr_url = f"{origin}/.well-known/oauth-protected-resource{parsed.path}"

        client, should_close = self._get_http()
        try:
            pr_resp = client.get(pr_url)
            if pr_resp.status_code != 200:
                raise MCPOAuthError(f"Protected resource discovery failed (status={pr_resp.status_code}).")
            pr = pr_resp.json()
            resource = str(pr.get("resource") or "")
            if resource != mcp_url:
                raise MCPOAuthSecurityError(
                    f"Protected resource mismatch: discovered '{resource}', expected '{mcp_url}'."
                )
            auth_servers = pr.get("authorization_servers") or []
            if not auth_servers or not isinstance(auth_servers, list):
                raise MCPOAuthError("Protected resource metadata missing authorization_servers.")
            auth_origin = _validate_https_or_localhost(
                str(auth_servers[0]).rstrip("/"),
                label="authorization_server",
                allow_localhost_http=False,
            )

            as_url = f"{auth_origin}/.well-known/oauth-authorization-server"
            as_resp = client.get(as_url)
            if as_resp.status_code != 200:
                raise MCPOAuthError(f"Authorization server discovery failed (status={as_resp.status_code}).")
            meta = as_resp.json()
        finally:
            if should_close:
                client.close()

        issuer = _validate_https_or_localhost(str(meta.get("issuer") or ""), label="issuer", allow_localhost_http=False)
        auth_ep = _validate_https_or_localhost(
            str(meta.get("authorization_endpoint") or ""),
            label="authorization_endpoint",
            allow_localhost_http=False,
        )
        tok_ep = _validate_https_or_localhost(
            str(meta.get("token_endpoint") or ""),
            label="token_endpoint",
            allow_localhost_http=False,
        )
        rev_ep = _validate_https_or_localhost(
            str(meta.get("revocation_endpoint") or ""),
            label="revocation_endpoint",
            allow_localhost_http=False,
        )
        pkce_methods = tuple(str(m) for m in (meta.get("code_challenge_methods_supported") or []))
        if "S256" not in pkce_methods:
            raise MCPOAuthSecurityError("Authorization server does not advertise PKCE S256 support.")
        scopes = tuple(str(s) for s in (meta.get("scopes_supported") or pr.get("scopes_supported") or []))
        if MIN_SCOPE not in scopes:
            raise MCPOAuthSecurityError(f"Authorization server does not advertise minimum scope '{MIN_SCOPE}'.")

        return OAuthDiscoveryMetadata(
            resource=resource,
            issuer=issuer,
            authorization_endpoint=auth_ep,
            token_endpoint=tok_ep,
            revocation_endpoint=rev_ep,
            scopes_supported=scopes,
            code_challenge_methods_supported=pkce_methods,
            client_id_metadata_document_supported=bool(meta.get("client_id_metadata_document_supported", False)),
            authorization_response_iss_parameter_supported=bool(
                meta.get("authorization_response_iss_parameter_supported", True)
            ),
        )

    def _prune_expired_states(self, now: float) -> None:
        expired = [k for k, tx in self._pending.items() if (now - tx.created_at) > PENDING_STATE_TTL_SECONDS]
        for k in expired:
            self._pending.pop(k, None)

    def start_authorization(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        request_write_scope: bool = False,
        discovery: OAuthDiscoveryMetadata | None = None,
    ) -> dict[str, Any]:
        """Generate an OAuth 2.1 + PKCE S256 authorization URL (minimum scope `adaption-mcp:read`)."""
        client_id, _, redirect_uri, server_url = self._validate_client_config()
        meta = discovery or self.discover_metadata(server_url=server_url)

        scope = f"{MIN_SCOPE} adaption-mcp:write" if request_write_scope else MIN_SCOPE
        verifier, challenge = generate_pkce_pair()
        state = secrets.token_urlsafe(32)
        now = time.time()

        tx = PendingOAuthTransaction(
            state=state,
            code_verifier=verifier,
            organization_id=organization_id,
            user_id=user_id,
            redirect_uri=redirect_uri,
            scope=scope,
            resource=meta.resource,
            issuer=meta.issuer,
            token_endpoint=meta.token_endpoint,
            revocation_endpoint=meta.revocation_endpoint,
            created_at=now,
        )
        with self._pending_lock:
            self._prune_expired_states(now)
            self._pending[state] = tx

        params = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": scope,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "resource": meta.resource,
            }
        )
        return {
            "authorization_url": f"{meta.authorization_endpoint}?{params}",
            "state": state,
            "scope": scope,
            "resource": meta.resource,
            "issuer": meta.issuer,
            "code_challenge_method": "S256",
        }

    def handle_callback(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        code: str,
        state: str,
        iss: str | None = None,
        redirect_uri: str | None = None,
    ) -> dict[str, Any]:
        """Validate state, issuer, redirect URI, prevent replay, exchange code with PKCE, encrypt & store."""
        client_id, client_secret, configured_redirect, _ = self._validate_client_config()
        if not code or not code.strip():
            raise MCPOAuthSecurityError("Authorization callback missing authorization code.")
        if not state or not state.strip():
            raise MCPOAuthSecurityError("Authorization callback missing state parameter.")

        now = time.time()
        with self._pending_lock:
            self._prune_expired_states(now)
            # Single-use consumption prevents authorization callback replay attacks.
            tx = self._pending.pop(state, None)

        if tx is None or not hmac.compare_digest(tx.state, state):
            raise MCPOAuthSecurityError("Invalid, expired, or already-used OAuth state parameter.")
        if tx.organization_id != organization_id or tx.user_id != user_id:
            raise MCPOAuthSecurityError("OAuth state does not belong to the authenticated tenant/user.")
        if (now - tx.created_at) > PENDING_STATE_TTL_SECONDS:
            raise MCPOAuthSecurityError("OAuth authorization transaction has expired.")

        if iss is not None and not hmac.compare_digest(iss.rstrip("/"), tx.issuer.rstrip("/")):
            raise MCPOAuthSecurityError(f"OAuth issuer validation failed: unexpected iss '{iss}'.")
        if iss is None:
            raise MCPOAuthSecurityError("OAuth callback missing required 'iss' parameter (RFC 9207).")

        effective_redirect = (redirect_uri or configured_redirect).strip()
        if not hmac.compare_digest(effective_redirect, tx.redirect_uri):
            raise MCPOAuthSecurityError("Exact redirect_uri validation failed.")

        form: dict[str, str] = {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "redirect_uri": tx.redirect_uri,
            "client_id": client_id,
            "code_verifier": tx.code_verifier,
            "resource": tx.resource,
        }
        if client_secret:
            form["client_secret"] = client_secret

        client, should_close = self._get_http()
        try:
            resp = client.post(tx.token_endpoint, data=form, headers={"Accept": "application/json"})
        finally:
            if should_close:
                client.close()

        if resp.status_code != 200:
            logger.warning("Adaption MCP OAuth token exchange failed (status=%s)", resp.status_code)
            raise MCPOAuthError(f"OAuth token exchange rejected by server (status={resp.status_code}).")

        tok_data = resp.json()
        access_token = str(tok_data.get("access_token") or "").strip()
        if not access_token:
            raise MCPOAuthError("Token endpoint response missing access_token.")
        refresh_token = str(tok_data.get("refresh_token") or "").strip() or None
        expires_in = int(tok_data.get("expires_in") or 3600)
        granted_scope = str(tok_data.get("scope") or tx.scope)

        bundle = MCPTokenBundle(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type=str(tok_data.get("token_type") or "Bearer"),
            scope=granted_scope,
            expires_at=time.time() + max(1, expires_in),
            resource=tx.resource,
            issuer=tx.issuer,
            token_endpoint=tx.token_endpoint,
            revocation_endpoint=tx.revocation_endpoint,
        )
        self._store.put(organization_id=organization_id, user_id=user_id, bundle=bundle)
        logger.info(
            "Stored encrypted Adaption MCP OAuth tokens for org=%s user=%s scope=%s",
            organization_id,
            user_id,
            granted_scope,
        )
        # NEVER return raw access_token or refresh_token!
        return self.get_status(organization_id=organization_id, user_id=user_id)

    def get_valid_access_token(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        now: float | None = None,
    ) -> str:
        """Return a valid MCP access token, performing refresh-token rotation automatically when expired."""
        client_id, client_secret, _, _ = self._validate_client_config()
        bundle = self._store.get(organization_id=organization_id, user_id=user_id)
        if bundle is None:
            raise MCPOAuthReauthRequiredError("No Adaption MCP OAuth credentials stored for this user.")

        if not bundle.is_expired(now=now):
            return bundle.access_token

        if not bundle.refresh_token:
            self._store.delete(organization_id=organization_id, user_id=user_id)
            raise MCPOAuthReauthRequiredError("MCP OAuth access token expired and no refresh token is available.")

        form: dict[str, str] = {
            "grant_type": "refresh_token",
            "refresh_token": bundle.refresh_token,
            "client_id": client_id,
            "resource": bundle.resource,
        }
        if client_secret:
            form["client_secret"] = client_secret

        client, should_close = self._get_http()
        try:
            resp = client.post(bundle.token_endpoint, data=form, headers={"Accept": "application/json"})
        finally:
            if should_close:
                client.close()

        if resp.status_code != 200:
            # Handle revoked or invalid refresh tokens safely by clearing local encrypted store.
            self._store.delete(organization_id=organization_id, user_id=user_id)
            raise MCPOAuthReauthRequiredError(
                f"MCP OAuth refresh token rejected or revoked (status={resp.status_code}); re-authorization required."
            )

        data = resp.json()
        new_access = str(data.get("access_token") or "").strip()
        if not new_access:
            self._store.delete(organization_id=organization_id, user_id=user_id)
            raise MCPOAuthReauthRequiredError("Refresh response missing access_token.")

        # Respect refresh token rotation: persist rotated refresh_token whenever returned.
        rotated_refresh = str(data.get("refresh_token") or "").strip() or bundle.refresh_token
        expires_in = int(data.get("expires_in") or 3600)
        refreshed = MCPTokenBundle(
            access_token=new_access,
            refresh_token=rotated_refresh,
            token_type=str(data.get("token_type") or bundle.token_type),
            scope=str(data.get("scope") or bundle.scope),
            expires_at=time.time() + max(1, expires_in),
            resource=bundle.resource,
            issuer=bundle.issuer,
            token_endpoint=bundle.token_endpoint,
            revocation_endpoint=bundle.revocation_endpoint,
        )
        self._store.put(organization_id=organization_id, user_id=user_id, bundle=refreshed)
        return refreshed.access_token

    def build_mcp_authorization_headers(
        self,
        *,
        organization_id: UUID,
        user_id: UUID,
        target_url: str,
        now: float | None = None,
    ) -> dict[str, str]:
        """Build Authorization header strictly for the configured MCP resource (refuses Responses API URLs!)."""
        expected = self._settings.adaption_mcp_server_url.rstrip("/")
        actual = (target_url or "").strip().rstrip("/")
        if actual != expected:
            raise MCPOAuthSecurityError(
                "MCP OAuth tokens are strictly restricted to ADAPTION_MCP_SERVER_URL and "
                "must NEVER be sent to the Adaption Responses API or any other endpoint."
            )
        token = self.get_valid_access_token(organization_id=organization_id, user_id=user_id, now=now)
        return {"Authorization": f"Bearer {token}"}

    def revoke_and_logout(self, *, organization_id: UUID, user_id: UUID) -> dict[str, Any]:
        """Revoke refresh & access tokens at Adaption's revocation endpoint and purge encrypted local store."""
        client_id, client_secret, _, _ = self._validate_client_config()
        bundle = self._store.get(organization_id=organization_id, user_id=user_id)
        revoked_remote = False

        if bundle is not None:
            client, should_close = self._get_http()
            try:
                for token_val, hint in (
                    (bundle.refresh_token, "refresh_token"),
                    (bundle.access_token, "access_token"),
                ):
                    if not token_val:
                        continue
                    form: dict[str, str] = {
                        "token": token_val,
                        "token_type_hint": hint,
                        "client_id": client_id,
                    }
                    if client_secret:
                        form["client_secret"] = client_secret
                    resp = client.post(bundle.revocation_endpoint, data=form)
                    if resp.status_code in {200, 204}:
                        revoked_remote = True
            finally:
                if should_close:
                    client.close()
            self._store.delete(organization_id=organization_id, user_id=user_id)

        return {
            "revoked": True,
            "revoked_remote": revoked_remote,
            "connected": False,
        }

    def get_status(self, *, organization_id: UUID, user_id: UUID) -> dict[str, Any]:
        """Return safe, non-secret connection status (NEVER exposes tokens)."""
        enabled = bool(self._settings.adaption_mcp_oauth_enabled)
        if not enabled:
            return {
                "enabled": False,
                "connected": False,
                "server_url": self._settings.adaption_mcp_server_url,
                "scope": None,
                "expires_at": None,
                "note": "Direct Adaption MCP OAuth 2.1 is disabled by default; Echo uses Adaption's managed GitHub connector via Stack.",
            }
        bundle = self._store.get(organization_id=organization_id, user_id=user_id)
        if bundle is None:
            return {
                "enabled": True,
                "connected": False,
                "server_url": self._settings.adaption_mcp_server_url,
                "scope": None,
                "expires_at": None,
                "note": "MCP OAuth 2.1 enabled; user authorization not yet completed.",
            }
        expires_iso = (
            datetime.fromtimestamp(bundle.expires_at, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if bundle.expires_at
            else None
        )
        return {
            "enabled": True,
            "connected": not bundle.is_expired(),
            "expired": bundle.is_expired(),
            "has_refresh_token": bool(bundle.refresh_token),
            "server_url": bundle.resource,
            "issuer": bundle.issuer,
            "scope": bundle.scope,
            "expires_at": expires_iso,
            "note": "Encrypted MCP OAuth 2.1 credentials stored backend-side (strictly separated from ADAPTION_API_KEY).",
        }


# Process-level singleton client keyed lazily by active settings encryption key
_MCP_CLIENT_LOCK = threading.Lock()
_MCP_CLIENTS: dict[tuple[bool, str, str, str], AdaptionMCPOAuthClient] = {}


def get_mcp_oauth_client(settings: Settings) -> AdaptionMCPOAuthClient:
    key = (
        bool(settings.adaption_mcp_oauth_enabled),
        settings.adaption_mcp_server_url,
        settings.adaption_mcp_client_id,
        settings.adaption_mcp_redirect_uri,
    )
    with _MCP_CLIENT_LOCK:
        client = _MCP_CLIENTS.get(key)
        if client is None:
            client = AdaptionMCPOAuthClient(settings)
            _MCP_CLIENTS[key] = client
        return client
