"""Comprehensive security & lifecycle tests for optional Adaption MCP OAuth 2.1 + PKCE S256 client.

Covers:
- Disabled-by-default behavior (`ADAPTION_MCP_OAUTH_ENABLED=false`)
- Protected resource + authorization server discovery (RFC 9728 + RFC 8414)
- PKCE S256 generation & verification
- State validation, single-use replay prevention, cross-tenant/user CSRF defense
- Issuer (`iss`, RFC 9207) validation and exact redirect_uri + HTTPS validation
- No dynamic client registration assumption (requires CIMD HTTPS URL or pre-registered client_id)
- Encrypted credential storage (ciphertext never contains plaintext tokens)
- Token expiry, automatic refresh token rotation, revoked refresh token cleanup
- Revocation & secure logout
- Strict authentication separation (MCP tokens NEVER permitted for Adaption Responses API!)
"""

from __future__ import annotations

import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import pytest

from backend.app.config import Settings
from backend.app.security.adaption_mcp_oauth import (
    DEFAULT_MCP_SERVER_URL,
    MIN_SCOPE,
    AdaptionMCPOAuthClient,
    EncryptedMCPTokenStore,
    MCPOAuthConfigError,
    MCPOAuthDisabledError,
    MCPOAuthReauthRequiredError,
    MCPOAuthSecurityError,
    generate_pkce_pair,
)

MCP_RESOURCE = "https://api.prod.adaptionlabs.ai/api/v1/mcp"
ISSUER = "https://api.prod.adaptionlabs.ai"
AUTH_EP = "https://api.prod.adaptionlabs.ai/api/v1/oauth/authorize"
TOKEN_EP = "https://api.prod.adaptionlabs.ai/api/v1/oauth/token"
REVOKE_EP = "https://api.prod.adaptionlabs.ai/api/v1/oauth/revoke"


def _enabled_settings(**overrides) -> Settings:
    defaults = dict(
        llm_provider="mock",
        adaption_mcp_oauth_enabled=True,
        adaption_mcp_server_url=MCP_RESOURCE,
        adaption_mcp_client_id="https://echo.example.com/.well-known/oauth-client.json",
        adaption_mcp_client_secret="",
        adaption_mcp_redirect_uri="https://echo.example.com/api/v1/integrations/adaption-mcp/callback",
        adaption_mcp_token_encryption_key="unit-test-encryption-key-material-32-bytes",
    )
    defaults.update(overrides)
    return Settings(**defaults)


def _mock_oauth_transport(state_tracker: dict) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/.well-known/oauth-protected-resource/api/v1/mcp"):
            return httpx.Response(
                200,
                json={
                    "resource": MCP_RESOURCE,
                    "authorization_servers": [ISSUER],
                    "scopes_supported": ["adaption-mcp:read", "adaption-mcp:write"],
                    "bearer_methods_supported": ["header"],
                },
            )
        if url.endswith("/.well-known/oauth-authorization-server"):
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": AUTH_EP,
                    "token_endpoint": TOKEN_EP,
                    "revocation_endpoint": REVOKE_EP,
                    "scopes_supported": ["adaption-mcp:read", "adaption-mcp:write"],
                    "response_types_supported": ["code"],
                    "grant_types_supported": ["authorization_code", "refresh_token"],
                    "code_challenge_methods_supported": ["S256"],
                    "token_endpoint_auth_methods_supported": ["client_secret_post", "none"],
                    "client_id_metadata_document_supported": True,
                    "authorization_response_iss_parameter_supported": True,
                },
            )
        if url == TOKEN_EP:
            body = parse_qs(request.content.decode("utf-8"))
            grant = body.get("grant_type", [""])[0]
            state_tracker.setdefault("token_requests", []).append(body)

            if grant == "authorization_code":
                # Verify PKCE S256 verifier matches recorded challenge!
                verifier = body["code_verifier"][0]
                expected_challenge = (
                    base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                    .rstrip(b"=")
                    .decode("ascii")
                )
                assert expected_challenge == state_tracker["expected_challenge"]
                return httpx.Response(
                    200,
                    json={
                        "access_token": "mcp_access_initial_token_xyz",
                        "refresh_token": "mcp_refresh_v1_secret",
                        "token_type": "Bearer",
                        "expires_in": 120,
                        "scope": "adaption-mcp:read",
                    },
                )
            if grant == "refresh_token":
                if state_tracker.get("revoke_refresh"):
                    return httpx.Response(400, json={"error": "invalid_grant"})
                assert body["refresh_token"][0] == state_tracker.get("expected_refresh", "mcp_refresh_v1_secret")
                return httpx.Response(
                    200,
                    json={
                        "access_token": "mcp_access_rotated_token_999",
                        "refresh_token": "mcp_refresh_v2_rotated_secret",
                        "token_type": "Bearer",
                        "expires_in": 300,
                        "scope": "adaption-mcp:read",
                    },
                )
        if url == REVOKE_EP:
            body = parse_qs(request.content.decode("utf-8"))
            state_tracker.setdefault("revocations", []).append(body)
            return httpx.Response(200, text="")
        return httpx.Response(404, json={"error": "not_found"})

    return httpx.MockTransport(handler)


def test_mcp_oauth_disabled_by_default() -> None:
    cfg = Settings(llm_provider="mock", adaption_mcp_oauth_enabled=False)
    client = AdaptionMCPOAuthClient(cfg)
    org_id, user_id = uuid4(), uuid4()

    status = client.get_status(organization_id=org_id, user_id=user_id)
    assert status["enabled"] is False
    assert status["connected"] is False
    assert status["server_url"] == DEFAULT_MCP_SERVER_URL

    with pytest.raises(MCPOAuthDisabledError):
        client.start_authorization(organization_id=org_id, user_id=user_id)


def test_mcp_oauth_requires_https_and_explicit_client_id_no_dcr() -> None:
    org_id, user_id = uuid4(), uuid4()

    # Missing client_id (no dynamic client registration assumed)
    c_no_id = AdaptionMCPOAuthClient(_enabled_settings(adaption_mcp_client_id=""))
    with pytest.raises(MCPOAuthConfigError, match="dynamic client registration"):
        c_no_id.start_authorization(organization_id=org_id, user_id=user_id)

    # Non-HTTPS redirect URI outside localhost rejected
    c_http_redir = AdaptionMCPOAuthClient(
        _enabled_settings(adaption_mcp_redirect_uri="http://prod.example.com/callback")
    )
    with pytest.raises(MCPOAuthConfigError, match="HTTPS"):
        c_http_redir.start_authorization(organization_id=org_id, user_id=user_id)

    # Non-HTTPS Client ID Metadata Document URL rejected
    c_http_cid = AdaptionMCPOAuthClient(
        _enabled_settings(adaption_mcp_client_id="http://echo.example.com/client.json")
    )
    with pytest.raises(MCPOAuthConfigError, match="HTTPS"):
        c_http_cid.start_authorization(organization_id=org_id, user_id=user_id)


def test_pkce_s256_generation() -> None:
    verifier, challenge = generate_pkce_pair()
    assert 43 <= len(verifier) <= 128
    assert "=" not in challenge
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    assert challenge == expected


def test_full_oauth21_discovery_pkce_callback_encryption_rotation_revocation_and_separation() -> None:
    tracker: dict = {}
    http_client = httpx.Client(transport=_mock_oauth_transport(tracker))
    store = EncryptedMCPTokenStore("strong-test-key-material-32-bytes")
    client = AdaptionMCPOAuthClient(_enabled_settings(), http_client=http_client, token_store=store)

    org_id, user_id = uuid4(), uuid4()
    other_user = uuid4()

    # 1. Discovery
    meta = client.discover_metadata()
    assert meta.resource == MCP_RESOURCE
    assert meta.issuer == ISSUER
    assert meta.authorization_endpoint == AUTH_EP
    assert meta.token_endpoint == TOKEN_EP
    assert meta.revocation_endpoint == REVOKE_EP
    assert "S256" in meta.code_challenge_methods_supported
    assert MIN_SCOPE in meta.scopes_supported

    # 2. Start Authorization (minimum scope adaption-mcp:read, PKCE S256)
    auth_start = client.start_authorization(organization_id=org_id, user_id=user_id)
    parsed = urlsplit(auth_start["authorization_url"])
    qs = parse_qs(parsed.query)
    assert qs["response_type"] == ["code"]
    assert qs["scope"] == [MIN_SCOPE]
    assert qs["code_challenge_method"] == ["S256"]
    assert qs["resource"] == [MCP_RESOURCE]
    assert "code_verifier" not in qs  # Verifier MUST remain backend-side!
    tracker["expected_challenge"] = qs["code_challenge"][0]
    state = auth_start["state"]

    # 3. Security validations on callback:
    # 3a. Wrong state rejected
    with pytest.raises(MCPOAuthSecurityError, match="state"):
        client.handle_callback(organization_id=org_id, user_id=user_id, code="abc", state="tampered-state", iss=ISSUER)

    # Start fresh tx for issuer / redirect / CSRF checks
    auth_start2 = client.start_authorization(organization_id=org_id, user_id=user_id)
    state2 = auth_start2["state"]
    # 3b. Cross-user CSRF rejected (and consumes state!)
    with pytest.raises(MCPOAuthSecurityError, match="does not belong"):
        client.handle_callback(organization_id=org_id, user_id=other_user, code="abc", state=state2, iss=ISSUER)

    # 3c. Issuer mismatch rejected
    auth_start3 = client.start_authorization(organization_id=org_id, user_id=user_id)
    with pytest.raises(MCPOAuthSecurityError, match="issuer"):
        client.handle_callback(
            organization_id=org_id,
            user_id=user_id,
            code="abc",
            state=auth_start3["state"],
            iss="https://evil.example.com",
        )

    # 3d. Missing iss rejected (RFC 9207)
    auth_start4 = client.start_authorization(organization_id=org_id, user_id=user_id)
    with pytest.raises(MCPOAuthSecurityError, match="missing required 'iss'"):
        client.handle_callback(
            organization_id=org_id,
            user_id=user_id,
            code="abc",
            state=auth_start4["state"],
            iss=None,
        )

    # 3e. Redirect URI mismatch rejected
    auth_start5 = client.start_authorization(organization_id=org_id, user_id=user_id)
    with pytest.raises(MCPOAuthSecurityError, match="redirect_uri"):
        client.handle_callback(
            organization_id=org_id,
            user_id=user_id,
            code="abc",
            state=auth_start5["state"],
            iss=ISSUER,
            redirect_uri="https://attacker.example.com/cb",
        )

    # 4. Valid callback -> exchanges code with PKCE verifier -> encrypts & stores tokens
    status = client.handle_callback(
        organization_id=org_id,
        user_id=user_id,
        code="valid-auth-code-123",
        state=state,
        iss=ISSUER,
    )
    assert status["connected"] is True
    assert status["scope"] == MIN_SCOPE
    # Status response MUST NEVER leak access_token or refresh_token!
    status_json = json.dumps(status)
    assert "mcp_access_initial_token_xyz" not in status_json
    assert "mcp_refresh_v1_secret" not in status_json

    # Verify stored ciphertext at rest is genuinely encrypted (no plaintext tokens!)
    blob = store.raw_ciphertext(organization_id=org_id, user_id=user_id)
    assert blob is not None
    assert b"mcp_access_initial_token_xyz" not in blob
    assert b"mcp_refresh_v1_secret" not in blob

    # 5. Replay attack with the already-used state MUST be rejected!
    with pytest.raises(MCPOAuthSecurityError, match="already-used"):
        client.handle_callback(
            organization_id=org_id,
            user_id=user_id,
            code="valid-auth-code-123",
            state=state,
            iss=ISSUER,
        )

    # 6. Strict authentication separation:
    # Allowed for ADAPTION_MCP_SERVER_URL
    headers = client.build_mcp_authorization_headers(
        organization_id=org_id,
        user_id=user_id,
        target_url=MCP_RESOURCE,
    )
    assert headers == {"Authorization": "Bearer mcp_access_initial_token_xyz"}

    # REFUSED for Responses API URL!
    with pytest.raises(MCPOAuthSecurityError, match="NEVER be sent to the Adaption Responses API"):
        client.build_mcp_authorization_headers(
            organization_id=org_id,
            user_id=user_id,
            target_url="https://api.prod.adaptionlabs.ai/api/v1/responses",
        )

    # 7. Token expiry triggers refresh token rotation!
    future_now = store.get(organization_id=org_id, user_id=user_id).expires_at + 10.0  # type: ignore[union-attr]
    rotated_access = client.get_valid_access_token(organization_id=org_id, user_id=user_id, now=future_now)
    assert rotated_access == "mcp_access_rotated_token_999"
    rotated_bundle = store.get(organization_id=org_id, user_id=user_id)
    assert rotated_bundle is not None
    assert rotated_bundle.refresh_token == "mcp_refresh_v2_rotated_secret"
    # Verify repr redacts tokens!
    assert "mcp_access_rotated_token_999" not in repr(rotated_bundle)
    assert "mcp_refresh_v2_rotated_secret" not in repr(rotated_bundle)

    # 8. Revocation & secure logout
    revoke_res = client.revoke_and_logout(organization_id=org_id, user_id=user_id)
    assert revoke_res["revoked"] is True
    assert revoke_res["revoked_remote"] is True
    assert revoke_res["connected"] is False
    assert len(tracker["revocations"]) == 2  # Both refresh_token and access_token revoked
    assert store.raw_ciphertext(organization_id=org_id, user_id=user_id) is None

    # 9. Revoked/invalid refresh token handling clears credentials and requires re-auth
    tracker["revoke_refresh"] = True
    auth_start6 = client.start_authorization(organization_id=org_id, user_id=user_id)
    tracker["expected_challenge"] = parse_qs(urlsplit(auth_start6["authorization_url"]).query)["code_challenge"][0]
    client.handle_callback(
        organization_id=org_id,
        user_id=user_id,
        code="fresh-code",
        state=auth_start6["state"],
        iss=ISSUER,
    )
    expired_time = store.get(organization_id=org_id, user_id=user_id).expires_at + 50.0  # type: ignore[union-attr]
    with pytest.raises(MCPOAuthReauthRequiredError, match="revoked"):
        client.get_valid_access_token(organization_id=org_id, user_id=user_id, now=expired_time)
    assert store.raw_ciphertext(organization_id=org_id, user_id=user_id) is None
    http_client.close()
