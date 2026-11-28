"""Public-client Sign in with ChatGPT for this local, open-source application.

Only documented OpenAI OAuth endpoints are used. Tokens never enter a browser
session or the repository. Registration metadata and credentials are stored
separately, and a process lock protects rotating refresh tokens.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

import auth_db
from providers import ProviderError

ISSUER = "https://auth.openai.com"
AUTHORIZE_URL = ISSUER + "/api/accounts/authorize"
TOKEN_URL = ISSUER + "/api/accounts/oauth/token"
DISCOVERY_URL = ISSUER + "/.well-known/openid-configuration"
JWKS_URL = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
DIRECT_SCOPE = "chatgpt.tokens.use.direct"
CALLBACK_PATH = "/auth/chatgpt/callback"
ATTEMPT_TTL = 600
TERMINAL_REFRESH_ERRORS = {
    "invalid_grant", "invalid_refresh_token", "token_expired", "refresh_token_expired",
    "refresh_token_invalidated", "refresh_token_reused",
}


def _default_directory() -> Path:
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "JARVIS"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "JARVIS"
    return Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "jarvis"


AUTH_DIRECTORY = _default_directory()
_file_mutex = threading.RLock()
_pending_mutex = threading.Lock()
_metadata_mutex = threading.Lock()
_pending: dict[str, "PendingSignIn"] = {}
_metadata_cache: tuple[float, dict[str, Any]] | None = None
_jwks_cache: tuple[float, dict[str, Any]] | None = None


class ChatGPTAuthError(ProviderError):
    def __init__(self, message: str, status_code: int = 400, *, code: str | None = None, canonical_url: str | None = None):
        super().__init__(message, status_code)
        self.code = code
        self.canonical_url = canonical_url


@dataclass
class PendingSignIn:
    user_key: str
    browser_id: str
    nonce: str
    verifier: str
    redirect_uri: str
    client_id: str
    account_id: str | None
    subject: str | None
    expires_at: float
    auth_epoch: int


def _user_key(user_id: int) -> str:
    if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id <= 0:
        raise ChatGPTAuthError("Sign in to your JARVIS workspace first.", 401)
    # SQLite user IDs are only unique inside their database. Never mix accounts
    # from another checkout/database belonging to this operating-system user.
    workspace = hashlib.sha256(str(auth_db.DATABASE_PATH.resolve()).encode()).hexdigest()[:24]
    return f"{workspace}:{user_id}"


@contextmanager
def _storage_lock() -> Iterator[None]:
    with _file_mutex:
        root = AUTH_DIRECTORY.resolve()
        if root.is_relative_to(Path(__file__).resolve().parent):
            raise ChatGPTAuthError("ChatGPT credentials must be stored outside the project folder.", 503)
        try:
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
            if AUTH_DIRECTORY.is_symlink():
                raise OSError("Unsafe credential directory")
            if os.name != "nt":
                root.chmod(0o700)
            lock_path = root / "session.lock"
            if lock_path.is_symlink():
                raise OSError("Unsafe credential lock")
            fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "r+b") as handle:
                if os.name == "nt":
                    import msvcrt
                    if os.fstat(handle.fileno()).st_size == 0:
                        handle.write(b"0"); handle.flush()
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if os.name == "nt":
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            raise ChatGPTAuthError("JARVIS could not access its protected ChatGPT account storage.", 503) from None


def _read(name: str) -> dict[str, Any]:
    path = AUTH_DIRECTORY / name
    if not path.exists():
        return {"version": 1, "users": {}}
    try:
        if path.is_symlink() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError
        if os.name != "nt":
            path.chmod(0o600)
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("users"), dict):
            raise ValueError
        return data
    except (OSError, ValueError, TypeError):
        raise ChatGPTAuthError("The local ChatGPT account file could not be read safely. Existing data was left unchanged.", 503) from None


def _write(name: str, data: dict[str, Any]) -> None:
    target = AUTH_DIRECTORY / name
    if target.is_symlink():
        raise ChatGPTAuthError("The local ChatGPT account file could not be updated safely.", 503)
    fd, temporary = tempfile.mkstemp(prefix=".session-", dir=AUTH_DIRECTORY)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name != "nt":
            os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _registrations(registry: dict[str, Any], user_key: str) -> dict[str, Any]:
    user = registry["users"].setdefault(user_key, {"active": None, "accounts": {}})
    if not isinstance(user, dict) or not isinstance(user.get("accounts"), dict):
        raise ChatGPTAuthError("The local ChatGPT registration file is invalid.", 503)
    return user


def _host_id(registry: dict[str, Any]) -> str:
    host = registry.get("host_id")
    if host is None:
        host = registry["host_id"] = "urn:uuid:" + str(uuid.uuid4())
    try:
        if not isinstance(host, str) or not host.startswith("urn:uuid:"):
            raise ValueError
        uuid.UUID(host[9:])
    except ValueError:
        raise ChatGPTAuthError("The saved ChatGPT host registration is invalid.", 503) from None
    return host


def _client() -> httpx.Client:
    return httpx.Client(timeout=15.0, follow_redirects=False, trust_env=False)


def _official_url(value: Any) -> str:
    if not isinstance(value, str):
        raise ChatGPTAuthError("OpenAI's sign-in configuration is incomplete.", 503)
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.netloc != "auth.openai.com" or parsed.query or parsed.fragment:
        raise ChatGPTAuthError("OpenAI's sign-in configuration could not be verified.", 503)
    return value


def _fetch_json(url: str) -> dict[str, Any]:
    try:
        with _client() as client:
            response = client.get(url, headers={"Accept": "application/json"})
            if response.status_code != 200 or len(response.content) > 1024 * 1024:
                raise ValueError
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
    except (httpx.HTTPError, ValueError, TypeError):
        raise ChatGPTAuthError("OpenAI sign-in could not be reached or verified. Please try again later.", 503) from None


def _metadata() -> dict[str, Any]:
    global _metadata_cache
    with _metadata_mutex:
        if _metadata_cache and _metadata_cache[0] > time.time():
            return _metadata_cache[1]
        data = _fetch_json(DISCOVERY_URL)
        if data.get("issuer") != ISSUER or data.get("authorization_endpoint") != AUTHORIZE_URL or data.get("token_endpoint") != TOKEN_URL:
            raise ChatGPTAuthError("OpenAI's sign-in configuration could not be verified.", 503)
        _official_url(data.get("jwks_uri"))
        if data.get("revocation_endpoint"):
            _official_url(data["revocation_endpoint"])
        _metadata_cache = (time.time() + 3600, data)
        return data


def _verify_id_token(token: str, client_id: str, nonce: str | None, expected_subject: str | None = None) -> dict[str, Any]:
    global _jwks_cache
    metadata = _metadata()
    try:
        header = jwt.get_unverified_header(token)
        algorithm = header.get("alg")
        kid = header.get("kid")
        if algorithm not in {"RS256", "ES256"} or not isinstance(kid, str) or not kid:
            raise ValueError
        for attempt in range(2):
            with _metadata_mutex:
                if attempt or not _jwks_cache or _jwks_cache[0] <= time.time():
                    _jwks_cache = (time.time() + 3600, _fetch_json(metadata["jwks_uri"]))
                keys = _jwks_cache[1].get("keys", [])
            candidates = [key for key in keys if isinstance(key, dict) and key.get("kid") == kid]
            if candidates:
                break
        if len(candidates) != 1:
            raise ValueError
        key_data = candidates[0]
        if key_data.get("use", "sig") != "sig" or key_data.get("alg", algorithm) != algorithm:
            raise ValueError
        key = jwt.PyJWK.from_dict(key_data, algorithm=algorithm).key
        claims = jwt.decode(token, key, algorithms=[algorithm], issuer=ISSUER, audience=client_id,
                            leeway=5, options={"require": ["iss", "sub", "aud", "exp", "iat"]})
        if not isinstance(claims.get("sub"), str) or not claims["sub"] or len(claims["sub"]) > 1024:
            raise ValueError
        if claims.get("azp") is not None and claims["azp"] != client_id:
            raise ValueError
        if isinstance(claims.get("aud"), list) and len(claims["aud"]) > 1 and claims.get("azp") != client_id:
            raise ValueError
        if nonce is not None and (not isinstance(claims.get("nonce"), str) or not hmac.compare_digest(claims["nonce"], nonce)):
            raise ValueError
        if expected_subject is not None and not hmac.compare_digest(claims["sub"], expected_subject):
            raise ValueError
        return claims
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        raise ChatGPTAuthError("The ChatGPT identity could not be verified. Start a fresh sign-in.", 401, code="identity_verification_failed") from None


def _token_request(form: dict[str, str]) -> dict[str, Any]:
    try:
        with _client() as client:
            response = client.post(TOKEN_URL, data=form, headers={"Accept": "application/json"})
            try:
                data = response.json()
            except ValueError:
                data = {}
            if response.status_code != 200:
                raw_code = data.get("error") if isinstance(data, dict) else None
                if isinstance(raw_code, dict):
                    raw_code = raw_code.get("code")
                code = raw_code if isinstance(raw_code, str) and raw_code in TERMINAL_REFRESH_ERRORS | {"invalid_client", "access_denied"} else "oauth_request_failed"
                status = 503 if response.status_code >= 500 or response.status_code == 429 else 401
                raise ChatGPTAuthError("ChatGPT could not complete this authorization. Try signing in again.", status, code=code)
            if not isinstance(data, dict):
                raise ValueError
            return data
    except ChatGPTAuthError:
        raise
    except (httpx.HTTPError, ValueError, TypeError):
        raise ChatGPTAuthError("ChatGPT authorization is temporarily unavailable. Your saved account was kept.", 503, code="oauth_unavailable") from None


def _client_id(value: Any) -> str:
    if (not isinstance(value, str) or not 1 <= len(value) <= 256 or value == "dynamic_agent_client"
            or any(c.isspace() or ord(c) < 32 for c in value)):
        raise ChatGPTAuthError("ChatGPT did not return a valid issued client registration. Start sign-in again.", 401)
    return value


def _revoke_refresh(client_id: str, refresh_token: str) -> bool:
    try:
        endpoint = _official_url(_metadata().get("revocation_endpoint"))
        for attempt in range(2):
            try:
                with _client() as client:
                    response = client.post(endpoint, data={"token": refresh_token,
                        "token_type_hint": "refresh_token", "client_id": client_id})
                if response.status_code == 200:
                    return True
                if response.status_code < 500:
                    break
            except httpx.HTTPError:
                pass
            if attempt == 0:
                time.sleep(0.2)
    except ChatGPTAuthError:
        pass
    return False


def _token(value: Any, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or len(value) > 64_000 or any(c.isspace() or ord(c) < 32 for c in value) or (required and not value):
        raise ChatGPTAuthError("OpenAI returned an incomplete authorization session. Sign in again.", 502)
    return value


def _token_record(data: dict[str, Any], claims: dict[str, Any], client_id: str, previous: dict[str, Any] | None = None) -> dict[str, Any]:
    previous = previous or {}
    scope = data.get("scope")
    if scope is None and previous:
        scopes = previous.get("scopes", [])
    elif isinstance(scope, str) and len(scope) <= 5000:
        scopes = scope.split()
    else:
        scopes = []
    direct = DIRECT_SCOPE in scopes
    access = _token(data.get("access_token"), required=direct)
    refresh = _token(data.get("refresh_token", previous.get("refresh_token")))
    id_token = _token(data.get("id_token", previous.get("id_token")), required=True)
    token_type = data.get("token_type", previous.get("token_type", "Bearer"))
    if access and (not isinstance(token_type, str) or token_type.lower() != "bearer"):
        raise ChatGPTAuthError("OpenAI returned an unsupported authorization session.", 502)
    try:
        expires = float(data.get("expires_in", 0 if direct else max(0, claims["exp"] - time.time())))
        if not math.isfinite(expires) or expires <= 0 or expires > 365 * 24 * 3600:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        raise ChatGPTAuthError("OpenAI returned an invalid session lifetime. Sign in again.", 502) from None
    return {
        "issuer": ISSUER, "subject": claims["sub"], "client_id": client_id,
        "access_token": access, "refresh_token": refresh, "id_token": id_token,
        "token_type": "Bearer", "scopes": scopes, "expires_at": time.time() + expires,
        "saved_at": time.time(), "session_id": previous.get("session_id") or secrets.token_urlsafe(24),
    }


def _matching_record(account: dict[str, Any], record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    if any(record.get(key) != account.get(key) for key in ("client_id", "issuer", "subject")):
        raise ChatGPTAuthError("This ChatGPT session does not match its saved account. Sign in again.", 401)
    return record


def status(user_id: int) -> dict[str, Any]:
    user_key = _user_key(user_id)
    with _storage_lock():
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        accounts = []
        for account_id, account in user["accounts"].items():
            record = _matching_record(account, credentials["users"].get(user_key, {}).get(account_id))
            direct = bool(record and DIRECT_SCOPE in record.get("scopes", []))
            connected = bool(record and (not direct or record.get("refresh_token") or record.get("expires_at", 0) > time.time()))
            accounts.append({"id": account_id, "label": account["label"], "email": account.get("email", ""),
                             "connected": connected, "planEnabled": connected and direct})
        active = next((account for account in accounts if account["id"] == user.get("active")), None)
        return {"success": True, "accounts": accounts, "activeAccountId": user.get("active"),
                "connected": bool(active and active["connected"]), "planEnabled": bool(active and active["planEnabled"])}


def start_sign_in(user_id: int, browser_id: str, origin: str, account_id: str | None = None, reconsent: bool = False) -> str:
    parsed = urlsplit(origin)
    try:
        port = parsed.port or 80
    except ValueError:
        raise ChatGPTAuthError("Open JARVIS at its local 127.0.0.1 address before signing in.", 400) from None
    canonical = f"http://127.0.0.1:{port}/"
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ChatGPTAuthError("Open JARVIS at its 127.0.0.1 address, then choose Continue with ChatGPT.", 400, canonical_url=canonical)
    if not isinstance(browser_id, str) or len(browser_id) < 20:
        raise ChatGPTAuthError("Refresh the JARVIS page before signing in.", 400)
    user_key = _user_key(user_id)
    with _storage_lock():
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        account = user["accounts"].get(account_id) if account_id is not None else None
        if account_id is not None and account is None:
            raise ChatGPTAuthError("Choose a saved ChatGPT account or add a new one.", 404)
        client_id = account["client_id"] if account else user.get("unfinished_client_id", "dynamic_agent_client")
        host = _host_id(registry)
        record = _matching_record(account, credentials["users"].get(user_key, {}).get(account_id)) if account else None
        user["auth_epoch"] = int(user.get("auth_epoch", 0)) + 1
        auth_epoch = user["auth_epoch"]
        _write("registrations.json", registry)
    state, nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    redirect_uri = canonical.rstrip("/") + CALLBACK_PATH
    pending = PendingSignIn(user_key, browser_id, nonce, verifier, redirect_uri, client_id, account_id,
                            account.get("subject") if account else None, time.time() + ATTEMPT_TTL, auth_epoch)
    with _pending_mutex:
        for old_state, attempt in list(_pending.items()):
            if attempt.expires_at <= time.time() or (attempt.browser_id == browser_id and attempt.user_key == user_key):
                del _pending[old_state]
        _pending[state] = pending
    params = {"client_id": client_id, "ext_agent_host_id": host, "response_type": "code", "redirect_uri": redirect_uri,
              "scope": SCOPES, "resource": RESOURCE, "state": state, "nonce": nonce,
              "code_challenge_method": "S256", "code_challenge": challenge}
    if client_id == "dynamic_agent_client":
        params["agent_name_hint"] = "JARVIS"
    else:
        if record and record.get("id_token"):
            params["id_token_hint"] = record["id_token"]
        if account and account.get("email"):
            params["login_hint"] = account["email"]
    if reconsent:
        params["prompt"] = "consent"
    return AUTHORIZE_URL + "?" + urlencode(params)


def finish_sign_in(user_id: int, browser_id: str | None, query: dict[str, str]) -> str:
    returned_state = query.get("state", "")
    with _pending_mutex:
        pending = _pending.pop(returned_state, None)
    if (pending is None or pending.expires_at <= time.time() or pending.user_key != _user_key(user_id)
            or not isinstance(browser_id, str) or not hmac.compare_digest(pending.browser_id, browser_id)):
        raise ChatGPTAuthError("This sign-in attempt is missing, expired, or already used. Choose Continue with ChatGPT again.", 401)
    if query.get("error"):
        raise ChatGPTAuthError("ChatGPT sign-in was cancelled or permission was declined. You can try again when ready.", 401)
    code = query.get("code")
    if not isinstance(code, str) or not code or len(code) > 4096:
        raise ChatGPTAuthError("ChatGPT did not return an authorization code. Start sign-in again.", 401)
    if pending.client_id == "dynamic_agent_client":
        client_id = _client_id(query.get("client_id"))
    else:
        client_id = _client_id(pending.client_id)
        if query.get("client_id") and query["client_id"] != client_id:
            raise ChatGPTAuthError("The returned ChatGPT client does not match the selected account.", 401)
    try:
        tokens = _token_request({"grant_type": "authorization_code", "client_id": client_id, "code": code,
                                 "code_verifier": pending.verifier, "redirect_uri": pending.redirect_uri, "resource": RESOURCE})
    except ChatGPTAuthError as error:
        if error.code == "invalid_grant" and pending.account_id is None:
            with _storage_lock():
                registry = _read("registrations.json")
                user = _registrations(registry, pending.user_key)
                if user.get("auth_epoch") == pending.auth_epoch:
                    user["unfinished_client_id"] = client_id
                    _write("registrations.json", registry)
        raise
    id_token = _token(tokens.get("id_token"), required=True)
    claims = _verify_id_token(id_token, client_id, pending.nonce, pending.subject)
    record = _token_record(tokens, claims, client_id)
    with _storage_lock():
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, pending.user_key)
        if user.get("auth_epoch") != pending.auth_epoch:
            confirmed = _revoke_refresh(client_id, record["refresh_token"]) if record["refresh_token"] else True
            message = "A newer account action cancelled this sign-in. Start again if you still want to connect this account."
            if not confirmed:
                message += " Remote cancellation was not confirmed; you can disconnect JARVIS in ChatGPT Settings."
            raise ChatGPTAuthError(message, 409)
        account_id = pending.account_id
        if account_id is None:
            account_id = next((key for key, account in user["accounts"].items()
                               if account["client_id"] == client_id and account["subject"] == claims["sub"]), None)
        if account_id is None:
            account_id = str(uuid.uuid4())
        existing = user["accounts"].get(account_id)
        if existing and (existing["client_id"] != client_id or existing["subject"] != claims["sub"]):
            raise ChatGPTAuthError("The ChatGPT identity changed during sign-in. Start again.", 401)
        email = claims.get("email", "")
        email = email if isinstance(email, str) and len(email) <= 320 and not any(ord(c) < 32 for c in email) else ""
        label = existing["label"] if existing else f"{email or 'ChatGPT account'} · {account_id[:8]}"
        user["accounts"][account_id] = {"client_id": client_id, "issuer": ISSUER, "subject": claims["sub"], "email": email, "label": label}
        credentials["users"].setdefault(pending.user_key, {})[account_id] = record
        user["active"] = account_id
        user.pop("unfinished_client_id", None)
        _write("registrations.json", registry)
        _write("credentials.json", credentials)
    return "ChatGPT is connected." if DIRECT_SCOPE in record["scopes"] else "ChatGPT is signed in, but using your plan is not enabled. Choose Reauthorize and allow plan access."


def select_account(user_id: int, account_id: str) -> dict[str, Any]:
    user_key = _user_key(user_id)
    with _storage_lock():
        registry = _read("registrations.json")
        user = _registrations(registry, user_key)
        if account_id not in user["accounts"]:
            raise ChatGPTAuthError("That ChatGPT account is not registered in this workspace.", 404)
        user["active"] = account_id
        user["auth_epoch"] = int(user.get("auth_epoch", 0)) + 1
        _write("registrations.json", registry)
    return status(user_id)


def get_access_token(user_id: int, expected_account_id: str | None = None) -> str:
    return get_access_session(user_id, expected_account_id)[0]


def get_access_session(user_id: int, expected_account_id: str | None = None) -> tuple[str, tuple[str, str, int]]:
    """Read the token and its trusted session snapshot under the same lock."""
    user_key = _user_key(user_id)
    with _storage_lock():
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        account_id = user.get("active")
        if expected_account_id is not None and expected_account_id != account_id:
            raise ChatGPTAuthError("The active ChatGPT account changed in another window. Refresh Connection settings and choose the intended account.", 409, code="chatgpt_account_changed")
        account = user["accounts"].get(account_id)
        record = _matching_record(account, credentials["users"].get(user_key, {}).get(account_id)) if account else None
        if not record:
            raise ChatGPTAuthError("Choose Continue with ChatGPT in Connection settings to connect your account.", 401, code="chatgpt_sign_in_required")
        if DIRECT_SCOPE not in record.get("scopes", []):
            raise ChatGPTAuthError("ChatGPT plan access is not enabled for this account. Choose Reauthorize in Connection settings and allow plan access.", 403, code="chatgpt_plan_permission_missing")
        context = (account_id, record["session_id"], int(user.get("auth_epoch", 0)))
        if record.get("access_token") and record.get("expires_at", 0) > time.time() + 60:
            return record["access_token"], context
        if not record.get("refresh_token"):
            raise ChatGPTAuthError("Your ChatGPT session expired. Continue with the saved account to sign in again.", 401, code="chatgpt_sign_in_required")
        try:
            tokens = _token_request({"grant_type": "refresh_token", "client_id": account["client_id"],
                                     "refresh_token": record["refresh_token"], "resource": RESOURCE})
        except ChatGPTAuthError as error:
            if error.code in TERMINAL_REFRESH_ERRORS:
                credentials["users"][user_key].pop(account_id, None)
                _write("credentials.json", credentials)
                raise ChatGPTAuthError("Your ChatGPT session can no longer be renewed. Continue with the saved account to sign in again.", 401, code="chatgpt_sign_in_required") from None
            raise
        claims = {"sub": account["subject"], "exp": time.time() + 3600}
        if tokens.get("id_token"):
            claims = _verify_id_token(_token(tokens["id_token"], required=True), account["client_id"], None, account["subject"])
        renewed = _token_record(tokens, claims, account["client_id"], previous=record)
        credentials["users"][user_key][account_id] = renewed
        _write("credentials.json", credentials)
        if DIRECT_SCOPE not in renewed["scopes"]:
            raise ChatGPTAuthError("ChatGPT plan access is no longer enabled. Choose Reauthorize in Connection settings and allow plan access.", 403, code="chatgpt_plan_permission_missing")
        return renewed["access_token"], context


def session_is_active(user_id: int, context: tuple[str, str, int] | None) -> bool:
    """A refresh keeps the session; switching, signing out or reauth cancels it."""
    if context is None:
        return False
    account_id, session_id, epoch = context
    with _storage_lock():
        user_key = _user_key(user_id)
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        if user.get("active") != account_id or user.get("auth_epoch", 0) != epoch:
            return False
        account = user["accounts"].get(account_id)
        record = _matching_record(account, credentials["users"].get(user_key, {}).get(account_id)) if account else None
        return bool(record and DIRECT_SCOPE in record.get("scopes", [])
                    and hmac.compare_digest(record.get("session_id", ""), session_id))


def access_token_is_active(user_id: int, token: str) -> bool:
    """Used between streamed chunks to stop a switched or signed-out session."""
    with _storage_lock():
        user_key = _user_key(user_id)
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        record = credentials["users"].get(user_key, {}).get(user.get("active"), {})
        saved = record.get("access_token", "")
        return bool(saved and DIRECT_SCOPE in record.get("scopes", []) and hmac.compare_digest(saved, token))


def sign_out(user_id: int, account_id: str | None = None) -> dict[str, Any]:
    user_key = _user_key(user_id)
    with _pending_mutex:
        for key, pending in list(_pending.items()):
            if pending.user_key == user_key:
                del _pending[key]
    confirmed: bool | None = None
    with _storage_lock():
        registry, credentials = _read("registrations.json"), _read("credentials.json")
        user = _registrations(registry, user_key)
        account_id = account_id or user.get("active")
        account = user["accounts"].get(account_id)
        if not account:
            raise ChatGPTAuthError("Choose a saved ChatGPT account to sign out.", 404)
        user["auth_epoch"] = int(user.get("auth_epoch", 0)) + 1
        _write("registrations.json", registry)
        record = _matching_record(account, credentials["users"].get(user_key, {}).get(account_id))
        if record and record.get("refresh_token"):
            confirmed = _revoke_refresh(account["client_id"], record["refresh_token"])
        if record:
            credentials["users"].get(user_key, {}).pop(account_id, None)
            _write("credentials.json", credentials)
    result = status(user_id)
    result["notice"] = ("Signed out on this device. Remote revocation was not confirmed; you can disconnect JARVIS in ChatGPT Settings."
                        if confirmed is False else "Signed out of this ChatGPT account. Its registration is saved for next time.")
    return result


class _OAuthLogFilter(logging.Filter):
    @staticmethod
    def _clean(value: Any) -> Any:
        if isinstance(value, str):
            return re.sub(r"(/auth/chatgpt/callback|/api/accounts/authorize)\?[^\s\"']*", r"\1?[redacted]", value)
        return value

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = self._clean(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(self._clean(item) for item in record.args)
        return True


def install_log_redaction() -> None:
    logger = logging.getLogger("werkzeug")
    if not any(isinstance(item, _OAuthLogFilter) for item in logger.filters):
        logger.addFilter(_OAuthLogFilter())
