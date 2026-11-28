"""Public OAuth boundaries with signed test identities and mocked HTTP only."""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import stat
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

import auth_db
import chatgpt_auth as auth

BROWSER = "test-browser-session-identity-123456"
ORIGIN = "http://127.0.0.1:5000"


@pytest.fixture
def oauth_server(mock_provider):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
    public_jwk.update(kid="test-key", use="sig", alg="RS256")
    server = {
        "client_id": "issued-opaque-client-001", "subject": "test-subject-001",
        "email": "student@example.test", "nonce": "", "scope": auth.SCOPES,
        "access_token": "opaque-test-access-secret", "refresh_token": "opaque-test-refresh-secret",
        "claims": {}, "requests": [], "refresh_count": 0, "revoke_count": 0,
        "token_status": 200, "refresh_status": 200, "revoke_status": 200,
    }

    def handler(request):
        server["requests"].append(request)
        if str(request.url) == auth.DISCOVERY_URL:
            return httpx.Response(200, json={
                "issuer": auth.ISSUER, "authorization_endpoint": auth.AUTHORIZE_URL,
                "token_endpoint": auth.TOKEN_URL, "jwks_uri": auth.JWKS_URL,
                "revocation_endpoint": auth.ISSUER + "/oauth/revoke",
            })
        if str(request.url) == auth.JWKS_URL:
            return httpx.Response(200, json={"keys": [public_jwk]})
        form = {key: values[0] for key, values in parse_qs(request.content.decode()).items()}
        if str(request.url) == auth.ISSUER + "/oauth/revoke":
            server["revoke_count"] += 1
            server["revoke_form"] = form
            return httpx.Response(server["revoke_status"])
        assert str(request.url) == auth.TOKEN_URL
        refresh = form["grant_type"] == "refresh_token"
        server["last_form"] = form
        if refresh:
            server["refresh_count"] += 1
        status = server["refresh_status"] if refresh else server["token_status"]
        if status != 200:
            return httpx.Response(status, json={
                "error": server.get("error", "invalid_grant"),
                "error_description": "private upstream body with token and user information",
            })
        claims = {
            "iss": auth.ISSUER, "sub": server["subject"], "aud": form["client_id"],
            "email": server["email"], "iat": int(time.time()), "exp": int(time.time()) + 3600,
            "nonce": server["nonce"],
        }
        claims.update(server["claims"])
        key = server.get("signing_key", private_key)
        identity = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})
        server["id_token"] = identity
        if server.get("before_token_return"):
            server["before_token_return"]()
        suffix = "-renewed" if refresh else ""
        result = {
            "id_token": identity, "access_token": server["access_token"] + suffix,
            "refresh_token": server["refresh_token"] + suffix,
            "scope": server["scope"], "token_type": "Bearer", "expires_in": 3600,
        }
        if refresh and server.get("omit_refresh_scope"):
            del result["scope"]
        return httpx.Response(200, json=result)

    mock_provider(handler)
    return server


def begin(server, *, user=1, browser=BROWSER, account_id=None, reconsent=False):
    url = auth.start_sign_in(user, browser, ORIGIN, account_id, reconsent)
    params = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
    server["nonce"] = params["nonce"]
    query = {"state": params["state"], "code": "test-authorization-code", "client_id": server["client_id"]}
    return params, query


def connect(server, *, user=1, browser=BROWSER):
    _, query = begin(server, user=user, browser=browser)
    auth.finish_sign_in(user, browser, query)
    return auth.status(user)["activeAccountId"]


def saved(name):
    return json.loads((auth.AUTH_DIRECTORY / name).read_text(encoding="utf-8"))


def expire_account(user, account_id):
    with auth._storage_lock():
        credentials = auth._read("credentials.json")
        credentials["users"][auth._user_key(user)][account_id]["expires_at"] = time.time() - 1
        auth._write("credentials.json", credentials)


def test_dynamic_registration_pkce_issued_client_and_private_storage(oauth_server):
    params, query = begin(oauth_server)
    pending = auth._pending[query["state"]]
    assert params["client_id"] == "dynamic_agent_client"
    assert params["agent_name_hint"] == "JARVIS"
    assert params["redirect_uri"] == ORIGIN + auth.CALLBACK_PATH
    assert params["resource"] == auth.RESOURCE
    assert params["scope"] == auth.SCOPES
    assert params["ext_agent_host_id"].startswith("urn:uuid:")
    assert params["code_challenge_method"] == "S256"
    assert params["code_challenge"] == base64.urlsafe_b64encode(
        hashlib.sha256(pending.verifier.encode()).digest()
    ).decode().rstrip("=")
    assert auth.finish_sign_in(1, BROWSER, query) == "ChatGPT is connected."
    form = oauth_server["last_form"]
    assert form["client_id"] == oauth_server["client_id"]
    assert form["redirect_uri"] == params["redirect_uri"]
    assert form["code_verifier"] == pending.verifier
    result = auth.status(1)
    assert result["connected"] and result["planEnabled"]
    assert len(result["accounts"]) == 1
    visible = json.dumps(result)
    metadata = json.dumps(saved("registrations.json"))
    for secret in (oauth_server["access_token"], oauth_server["refresh_token"], oauth_server["id_token"]):
        assert secret not in visible
        assert secret not in metadata
    assert oauth_server["client_id"] not in visible
    assert auth.get_access_token(1, result["activeAccountId"]) == oauth_server["access_token"]
    if os.name != "nt":
        assert stat.S_IMODE(auth.AUTH_DIRECTORY.stat().st_mode) == 0o700
        for name in ("registrations.json", "credentials.json", "session.lock"):
            assert stat.S_IMODE((auth.AUTH_DIRECTORY / name).stat().st_mode) == 0o600
    assert not list(auth.AUTH_DIRECTORY.glob(".session-*"))


@pytest.mark.parametrize("failure", ["unknown", "expired", "browser", "user"])
def test_bad_state_never_exchanges_a_code(oauth_server, failure):
    _, query = begin(oauth_server)
    browser, user = BROWSER, 1
    if failure == "unknown":
        query["state"] = "unrecognized-state"
    elif failure == "expired":
        auth._pending[query["state"]].expires_at = time.time() - 1
    elif failure == "browser":
        browser = "different-browser-session-123456"
    else:
        user = 2
    with pytest.raises(auth.ChatGPTAuthError, match="missing, expired, or already used"):
        auth.finish_sign_in(user, browser, query)
    assert oauth_server["requests"] == []
    assert not auth.status(1)["connected"]


def test_callback_is_one_time_even_after_success(oauth_server):
    _, query = begin(oauth_server)
    auth.finish_sign_in(1, BROWSER, query)
    count = len(oauth_server["requests"])
    with pytest.raises(auth.ChatGPTAuthError, match="already used"):
        auth.finish_sign_in(1, BROWSER, query)
    assert len(oauth_server["requests"]) == count


@pytest.mark.parametrize("claim,value", [
    ("iss", "https://untrusted.example"), ("aud", "another-client"),
    ("nonce", "wrong-nonce"), ("exp", 1), ("sub", ""), ("azp", "another-client"),
])
def test_unverified_identities_never_save_tokens(oauth_server, claim, value):
    _, query = begin(oauth_server)
    oauth_server["claims"] = {claim: value}
    with pytest.raises(auth.ChatGPTAuthError) as error:
        auth.finish_sign_in(1, BROWSER, query)
    assert error.value.code == "identity_verification_failed"
    assert not auth.status(1)["connected"]
    assert not (auth.AUTH_DIRECTORY / "credentials.json").exists()


def test_signature_failure_is_rejected(oauth_server):
    oauth_server["signing_key"] = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    _, query = begin(oauth_server)
    with pytest.raises(auth.ChatGPTAuthError) as error:
        auth.finish_sign_in(1, BROWSER, query)
    assert error.value.code == "identity_verification_failed"
    assert not auth.status(1)["accounts"]


def test_returning_registration_checks_client_and_subject(oauth_server):
    account_id = connect(oauth_server)
    host = saved("registrations.json")["host_id"]
    params, query = begin(oauth_server, account_id=account_id, reconsent=True)
    assert params["client_id"] == oauth_server["client_id"]
    assert "agent_name_hint" not in params
    assert params["ext_agent_host_id"] == host
    assert params["prompt"] == "consent"
    assert params["login_hint"] == oauth_server["email"]
    assert params["id_token_hint"] == oauth_server["id_token"]
    query["client_id"] = "different-issued-client"
    count = len(oauth_server["requests"])
    with pytest.raises(auth.ChatGPTAuthError, match="does not match"):
        auth.finish_sign_in(1, BROWSER, query)
    assert len(oauth_server["requests"]) == count
    before = saved("credentials.json")
    _, query = begin(oauth_server, account_id=account_id)
    query.pop("client_id")  # A returning callback may omit the issued ID.
    oauth_server["subject"] = "different-identity"
    with pytest.raises(auth.ChatGPTAuthError, match="could not be verified"):
        auth.finish_sign_in(1, BROWSER, query)
    assert saved("credentials.json") == before


def test_missing_plan_grant_keeps_identity_but_disables_inference(oauth_server):
    oauth_server["scope"] = "openid profile email offline_access"
    _, query = begin(oauth_server)
    notice = auth.finish_sign_in(1, BROWSER, query)
    assert "Reauthorize" in notice
    result = auth.status(1)
    assert result["connected"] is True
    assert result["planEnabled"] is False
    with pytest.raises(auth.ChatGPTAuthError) as error:
        auth.get_access_token(1)
    assert error.value.status_code == 403
    assert error.value.code == "chatgpt_plan_permission_missing"


def test_accounts_are_explicit_and_isolated_by_user_and_database(oauth_server, monkeypatch, tmp_path):
    first = connect(oauth_server)
    first_token = oauth_server["access_token"]
    oauth_server.update(client_id="issued-opaque-client-002", access_token="second-access-token")
    second = connect(oauth_server)
    assert first != second
    assert len(auth.status(1)["accounts"]) == 2  # Same email never merges registrations.
    with pytest.raises(auth.ChatGPTAuthError) as error:
        auth.get_access_token(1, expected_account_id=first)
    assert error.value.status_code == 409
    assert error.value.code == "chatgpt_account_changed"
    assert auth.get_access_token(1, second) == "second-access-token"
    assert auth.access_token_is_active(1, first_token) is False
    auth.select_account(1, first)
    assert auth.get_access_token(1, first) == first_token
    assert not auth.status(2)["accounts"]
    with pytest.raises(auth.ChatGPTAuthError):
        auth.select_account(2, first)
    monkeypatch.setattr(auth_db, "DATABASE_PATH", tmp_path / "another-workspace.sqlite3")
    assert not auth.status(1)["accounts"]


def test_rotating_refresh_is_serialized_and_keeps_prior_scope_when_omitted(oauth_server):
    account_id = connect(oauth_server)
    expire_account(1, account_id)
    oauth_server["omit_refresh_scope"] = True
    with ThreadPoolExecutor(max_workers=2) as pool:
        tokens = list(pool.map(lambda _: auth.get_access_token(1, account_id), range(2)))
    assert tokens == [oauth_server["access_token"] + "-renewed"] * 2
    assert oauth_server["refresh_count"] == 1
    form = oauth_server["last_form"]
    assert form["client_id"] == oauth_server["client_id"]
    assert form["refresh_token"] == oauth_server["refresh_token"]
    assert form["resource"] == auth.RESOURCE
    assert "scope" not in form
    record = saved("credentials.json")["users"][auth._user_key(1)][account_id]
    assert record["refresh_token"] == oauth_server["refresh_token"] + "-renewed"
    assert auth.DIRECT_SCOPE in record["scopes"]


@pytest.mark.parametrize("status,terminal", [(400, True), (503, False)])
def test_refresh_failure_clears_only_terminal_sessions(oauth_server, status, terminal):
    account_id = connect(oauth_server)
    expire_account(1, account_id)
    oauth_server.update(refresh_status=status, error="invalid_grant" if terminal else "temporarily_unavailable")
    before = saved("credentials.json")
    with pytest.raises(auth.ChatGPTAuthError) as error:
        auth.get_access_token(1)
    assert "private upstream body" not in str(error.value)
    assert account_id in saved("registrations.json")["users"][auth._user_key(1)]["accounts"]
    if terminal:
        assert account_id not in saved("credentials.json")["users"][auth._user_key(1)]
        assert not auth.status(1)["connected"]
    else:
        assert saved("credentials.json") == before


@pytest.mark.parametrize("remote_success", [True, False])
def test_sign_out_revokes_then_clears_credentials_but_keeps_registration(oauth_server, monkeypatch, remote_success):
    account_id = connect(oauth_server)
    host = saved("registrations.json")["host_id"]
    begin(oauth_server, account_id=account_id)
    monkeypatch.setattr(auth.time, "sleep", lambda seconds: None)
    oauth_server["revoke_status"] = 200 if remote_success else 503
    result = auth.sign_out(1, account_id)
    assert not result["connected"] and not result["planEnabled"]
    assert result["activeAccountId"] == account_id
    assert len(result["accounts"]) == 1
    assert auth._pending == {}
    assert saved("registrations.json")["host_id"] == host
    assert account_id not in saved("credentials.json")["users"][auth._user_key(1)]
    assert oauth_server["revoke_form"] == {
        "token": oauth_server["refresh_token"], "token_type_hint": "refresh_token",
        "client_id": oauth_server["client_id"],
    }
    assert oauth_server["revoke_count"] == (1 if remote_success else 2)
    assert ("not confirmed" in result["notice"]) is not remote_success
    params, _ = begin(oauth_server, account_id=account_id)
    assert params["client_id"] == oauth_server["client_id"]
    assert "id_token_hint" not in params


def test_inflight_callback_cannot_undo_a_newer_account_action(oauth_server):
    _, query = begin(oauth_server)

    def cancel_attempt():
        with auth._storage_lock():
            registry = auth._read("registrations.json")
            registry["users"][auth._user_key(1)]["auth_epoch"] += 1
            auth._write("registrations.json", registry)

    oauth_server["before_token_return"] = cancel_attempt
    with pytest.raises(auth.ChatGPTAuthError, match="newer account action"):
        auth.finish_sign_in(1, BROWSER, query)
    assert oauth_server["revoke_count"] == 1
    assert not auth.status(1)["connected"]


def test_failed_first_exchange_reuses_issued_registration(oauth_server):
    _, query = begin(oauth_server)
    oauth_server["token_status"] = 400
    with pytest.raises(auth.ChatGPTAuthError):
        auth.finish_sign_in(1, BROWSER, query)
    params, _ = begin(oauth_server)
    assert params["client_id"] == oauth_server["client_id"]
    assert "agent_name_hint" not in params


def test_route_callback_is_clean_private_and_never_exposes_tokens(client, oauth_server):
    response = client.post("/api/chatgpt/sign-in", json={})
    assert response.status_code == 400
    assert response.get_json()["canonicalUrl"].startswith("http://127.0.0.1:")
    response = client.post("/api/chatgpt/sign-in", json={}, base_url=ORIGIN)
    params = {key: values[0] for key, values in parse_qs(urlsplit(response.get_json()["authorizationUrl"]).query).items()}
    oauth_server["nonce"] = params["nonce"]
    response = client.get(auth.CALLBACK_PATH, query_string={
        "state": params["state"], "code": "private-authorization-code", "client_id": oauth_server["client_id"],
    }, base_url=ORIGIN)
    assert response.status_code == 302
    assert response.headers["Location"] == "/?settings=1"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    visible = response.get_data(as_text=True) + str(response.headers)
    for secret in (oauth_server["access_token"], oauth_server["refresh_token"], oauth_server["id_token"], "private-authorization-code"):
        assert secret not in visible
    result = client.get("/api/chatgpt/status", base_url=ORIGIN).get_json()
    assert result["connected"] and result["planEnabled"]
    assert result["notice"] == "ChatGPT is connected."
    bad = client.get(auth.CALLBACK_PATH, query_string={"state": "private-unknown-state", "error_description": "private upstream details"}, base_url=ORIGIN)
    assert bad.headers["Location"] == "/?settings=1"
    assert "private upstream details" not in client.get("/api/chatgpt/status", base_url=ORIGIN).get_data(as_text=True)


def test_api_requires_the_visible_account_before_any_model_request(client, application, oauth_server, monkeypatch):
    import app as module

    user = application.config["LOCAL_USER_ID"]
    account_id = connect(oauth_server, user=user)
    seen = []

    def models(config):
        seen.append(config.api_key)
        return [{"id": "test-chat", "name": "Test chat"}]

    monkeypatch.setattr(module, "list_models", models)
    for payload in ({"provider": "chatgpt"}, {"provider": "chatgpt", "accountId": "stale-account"}):
        response = client.post("/api/models", json=payload)
        assert response.status_code == 409
        assert response.get_json()["code"] == "chatgpt_account_changed"
    assert seen == []
    response = client.post("/api/models", json={"provider": "chatgpt", "accountId": account_id})
    assert response.status_code == 200
    assert seen == [oauth_server["access_token"]]
    assert oauth_server["access_token"] not in response.get_data(as_text=True)


def test_stream_stops_after_account_change_and_closes_upstream(client, application, oauth_server, monkeypatch):
    import app as module

    user = application.config["LOCAL_USER_ID"]
    first = connect(oauth_server, user=user)
    oauth_server.update(client_id="second-client", access_token="second-token")
    second = connect(oauth_server, user=user)
    auth.select_account(user, first)
    closed = []

    def stream(config, messages):
        try:
            yield {"type": "token", "content": "First chunk"}
            auth.select_account(user, second)
            yield {"type": "token", "content": "Must not be delivered"}
            yield {"type": "done", "provider": "chatgpt", "model": "test-chat"}
        finally:
            closed.append(True)

    monkeypatch.setattr(module, "stream_chat", stream)
    response = client.post("/api/chat", json={
        "provider": "chatgpt", "accountId": first, "model": "test-chat",
        "messages": [{"role": "user", "content": "Hello"}],
    })
    events = [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    assert [event["type"] for event in events] == ["token", "error"]
    assert events[-1]["code"] == "chatgpt_account_changed"
    assert "Must not be delivered" not in response.get_data(as_text=True)
    assert closed == [True]


def test_refresh_keeps_stream_alive_but_reauth_and_signout_invalidate_snapshot(client, application, oauth_server, monkeypatch):
    import app as module

    user = application.config["LOCAL_USER_ID"]
    account_id = connect(oauth_server, user=user)
    _, original_context = auth.get_access_session(user, account_id)

    def stream(config, messages):
        yield {"type": "token", "content": "Before refresh"}
        expire_account(user, account_id)
        renewed_token = auth.get_access_token(user, account_id)
        assert renewed_token != config.api_key
        assert auth.session_is_active(user, config._chatgpt_session)
        yield {"type": "token", "content": "After refresh"}
        yield {"type": "done", "provider": "chatgpt", "model": "test-chat"}

    monkeypatch.setattr(module, "stream_chat", stream)
    response = client.post("/api/chat", json={
        "provider": "chatgpt", "accountId": account_id, "model": "test-chat",
        "messages": [{"role": "user", "content": "Hello"}],
    })
    events = [json.loads(line) for line in response.get_data(as_text=True).splitlines()]
    assert [event["type"] for event in events] == ["token", "token", "done"]
    assert oauth_server["refresh_count"] == 1
    assert auth.get_access_session(user, account_id)[1] == original_context

    _, query = begin(oauth_server, user=user, account_id=account_id, reconsent=True)
    auth.finish_sign_in(user, BROWSER, query)
    assert not auth.session_is_active(user, original_context)
    _, replacement_context = auth.get_access_session(user, account_id)
    assert replacement_context[1] != original_context[1]
    assert auth.session_is_active(user, replacement_context)
    auth.sign_out(user, account_id)
    assert not auth.session_is_active(user, replacement_context)


def test_callback_access_logs_redact_query_arguments():
    record = logging.LogRecord("werkzeug", logging.INFO, __file__, 1, '%s "%s" %s',
        ("127.0.0.1", "GET /auth/chatgpt/callback?code=private-code&state=private-state HTTP/1.1", "302"), None)
    assert auth._OAuthLogFilter().filter(record)
    assert "private-code" not in record.getMessage()
    assert "private-state" not in record.getMessage()
    assert "callback?[redacted]" in record.getMessage()


def test_cli_uses_saved_local_account_and_redacts_opaque_session_token(oauth_server, monkeypatch, capsys):
    import check_connection as checker

    auth_db.init_db()
    local_user = auth_db.ensure_local_user()
    connect(oauth_server, user=local_user)
    monkeypatch.setattr(checker, "load_dotenv", lambda *args, **kwargs: False)
    seen = []

    def models(config):
        seen.append(config.api_key)
        return [{"id": "model-" + config.api_key, "name": "Test model"}]

    monkeypatch.setattr(checker, "list_models", models)
    assert checker.main(["--json"]) == 0
    output = capsys.readouterr().out
    assert seen == [oauth_server["access_token"]]
    assert oauth_server["access_token"] not in output
    assert oauth_server["refresh_token"] not in output
    assert oauth_server["id_token"] not in output
    result = json.loads(output)
    assert result["provider"] == "chatgpt"
    assert result["models"] == ["model-[redacted]"]
