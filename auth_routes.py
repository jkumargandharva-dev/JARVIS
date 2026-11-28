from __future__ import annotations

import os
import re
import secrets
from functools import wraps
from urllib.parse import urlencode

import httpx
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for

from auth_db import (
    create_email_user,
    create_google_user,
    find_oauth_user,
    find_user_by_email,
    find_user_by_id,
    init_db,
    link_google_account,
    normalize_email,
    verify_password,
)


auth = Blueprint("auth", __name__)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            if request.path.startswith("/api/") or request.path == "/ask":
                return jsonify({"success": False, "error": "Please sign in to continue."}), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def current_user():
    if not current_app.config.get("JARVIS_REQUIRE_LOGIN", False):
        local_user_id = current_app.config.get("LOCAL_USER_ID")
        return find_user_by_id(local_user_id) if isinstance(local_user_id, int) else None
    user_id = session.get("user_id")
    if not isinstance(user_id, int):
        return None
    return find_user_by_id(user_id)


def _login_user(user) -> None:
    session.clear()
    session["user_id"] = int(user["id"])
    session.permanent = True


def _safe_next_url(value: str | None) -> str:
    # Only allow local relative paths; never redirect to an arbitrary host.
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return "/"


def csrf_token() -> str:
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def _csrf_valid() -> bool:
    submitted = request.form.get("csrf_token", "")
    expected = session.get("csrf_token", "")
    return bool(submitted and expected and secrets.compare_digest(submitted, expected))


def _google_configured() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def _google_redirect_uri() -> str:
    return os.getenv(
        "GOOGLE_OAUTH_REDIRECT_URI",
        "http://127.0.0.1:5000/auth/google/callback",
    )


@auth.app_context_processor
def inject_auth_user():
    return {"current_user": current_user(), "csrf_token": csrf_token()}


@auth.route("/auth/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not _csrf_valid():
            flash("This form expired. Please try again.", "error")
            return redirect(url_for("auth.login", next=_safe_next_url(request.form.get("next"))))
        email = normalize_email(request.form.get("email", ""))
        password = request.form.get("password", "")
        if not EMAIL_PATTERN.fullmatch(email) or not password:
            flash("Enter a valid email address and password.", "error")
        else:
            user = find_user_by_email(email)
            if not verify_password(user, password):
                flash("The email or password is incorrect.", "error")
            else:
                _login_user(user)
                return redirect(_safe_next_url(request.form.get("next")))

    return render_template("login.html", next_url=_safe_next_url(request.args.get("next")))


@auth.route("/auth/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        if not _csrf_valid():
            flash("This form expired. Please try again.", "error")
            return redirect(url_for("auth.register"))
        email = normalize_email(request.form.get("email", ""))
        display_name = request.form.get("display_name", "").strip()
        password = request.form.get("password", "")
        confirmation = request.form.get("password_confirmation", "")

        if not EMAIL_PATTERN.fullmatch(email):
            flash("Enter a valid email address.", "error")
        elif len(password) < 10:
            flash("Use a password with at least 10 characters.", "error")
        elif password != confirmation:
            flash("The password confirmation does not match.", "error")
        elif find_user_by_email(email):
            flash("An account with that email already exists. Try signing in.", "error")
        else:
            user = create_email_user(email, display_name, password)
            _login_user(user)
            return redirect("/")

    return render_template("register.html")


@auth.route("/auth/logout", methods=["POST"])
def logout():
    if not _csrf_valid():
        flash("This form expired. Please try again.", "error")
        return redirect(url_for("auth.login"))
    session.clear()
    return redirect(url_for("auth.login"))


@auth.route("/auth/google")
def google_login():
    if not _google_configured():
        flash("Google sign-in is not configured yet.", "error")
        return redirect(url_for("auth.login"))

    state = secrets.token_urlsafe(32)
    session["oauth_state"] = state
    session["oauth_next"] = _safe_next_url(request.args.get("next"))
    params = {
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "redirect_uri": _google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return redirect("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))


@auth.route("/auth/google/callback")
def google_callback():
    returned_state = request.args.get("state")
    expected_state = session.pop("oauth_state", None)
    next_url = session.pop("oauth_next", "/")

    if not returned_state or not expected_state or not secrets.compare_digest(returned_state, expected_state):
        flash("Google sign-in could not be verified. Please try again.", "error")
        return redirect(url_for("auth.login"))

    error = request.args.get("error")
    if error:
        flash("Google sign-in was cancelled or declined.", "error")
        return redirect(url_for("auth.login"))

    code = request.args.get("code")
    if not code or not _google_configured():
        flash("Google sign-in configuration is incomplete.", "error")
        return redirect(url_for("auth.login"))

    try:
        token_response = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": os.environ["GOOGLE_CLIENT_ID"],
                "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
                "redirect_uri": _google_redirect_uri(),
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        token_response.raise_for_status()
        access_token = token_response.json().get("access_token")
        if not access_token:
            raise ValueError("No access token returned")

        profile_response = httpx.get(
            "https://openidconnect.googleapis.com/v1/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10,
        )
        profile_response.raise_for_status()
        profile = profile_response.json()
        email = normalize_email(profile.get("email", ""))
        provider_subject = str(profile.get("sub", ""))
        if not profile.get("email_verified") or not EMAIL_PATTERN.fullmatch(email) or not provider_subject:
            raise ValueError("Google profile is incomplete or unverified")

        user = find_oauth_user("google", provider_subject)
        if user is None:
            existing_user = find_user_by_email(email)
            if existing_user is not None:
                # Never silently merge identities. Require the user to be
                # logged in with the existing account before linking Google.
                if session.get("user_id") == existing_user["id"]:
                    link_google_account(existing_user["id"], provider_subject)
                    user = existing_user
                else:
                    flash("An account already exists for this email. Sign in with your password first, then link Google from account settings.", "error")
                    return redirect(url_for("auth.login"))
            else:
                user = create_google_user(
                    email,
                    profile.get("name", "JARVIS User"),
                    profile.get("picture"),
                    provider_subject,
                )

        _login_user(user)
        return redirect(next_url)
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        current_app.logger.warning("Google OAuth callback failed")
        flash("Google sign-in could not be completed. Please try again.", "error")
        return redirect(url_for("auth.login"))
