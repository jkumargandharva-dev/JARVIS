"""Check a JARVIS provider without exposing credentials or conversation text.

The default check only lists models. Use --chat explicitly to request a short
generated reply. Exit codes: 0 success, 1 provider/runtime failure, 2 setup error,
and 130 when interrupted. ChatGPT uses the account connected in the local UI;
other provider keys come from the environment or this folder's .env.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from providers import PROVIDERS, ProviderError, default_provider, list_models, resolve_provider, stream_chat

ENV_PATH = Path(__file__).resolve().with_name(".env")
MODEL_PREVIEW_LIMIT = 20
CHECK_PROMPT = "Reply with one short sentence confirming this connection works."


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, _message: str) -> None:
        # argparse's usual error includes the rejected arguments. A mistakenly
        # supplied --api-key must never echo its value into a terminal/report.
        raise ValueError("Invalid arguments. Run --help for supported options. Keep API keys in .env or environment variables.")


def _parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=tuple(PROVIDERS), help="override the provider selected in .env")
    parser.add_argument("--model", help="model ID for an explicit --chat check; otherwise use the configured model")
    parser.add_argument("--chat", action="store_true", help="make one short real request; uses the selected ChatGPT plan or provider's usage")
    parser.add_argument("--json", action="store_true", help="print a concise shareable JSON report")
    return parser


def _redact(value: Any, session_secrets: tuple[str, ...] = ()) -> Any:
    """Sanitize every report string, including model IDs returned by a provider."""
    if isinstance(value, dict):
        return {key: _redact(item, session_secrets) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact(item, session_secrets) for item in value]
    if not isinstance(value, str):
        return value
    secret_values = {
        item.strip() for name, item in os.environ.items()
        if name.upper().endswith(("_API_KEY", "_TOKEN", "_SECRET", "_SECRET_KEY")) and item.strip()
    }
    secret_values.update(secret for secret in session_secrets if secret)
    for secret in sorted(secret_values, key=len, reverse=True):
        value = value.replace(secret, "[redacted]")
    value = re.sub(r"\b(?:sk-|gsk_|gh[pousr]_|github_pat_)[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{25,}|eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "[redacted]", value)
    return re.sub(r"[\x00-\x1f\x7f]", " ", value)


def _print_report(report: dict[str, Any], as_json: bool, session_secrets: tuple[str, ...] = ()) -> None:
    report = _redact(report, session_secrets)
    if as_json:
        print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
        return
    label = "PASS" if report["ok"] else "FAIL"
    print(f"{label} · JARVIS {report['check']} check · {report.get('provider') or 'configuration'}")
    if report.get("model"):
        print(f"Model: {report['model']}")
    print(f"Elapsed: {report['elapsed_seconds']:.3f}s")
    if not report["ok"]:
        print(report["error"]["message"])
        print(f"Exit status: {report['exit_code']}")
        return
    if report["check"] == "models":
        print(f"Models available: {report['model_count']} (showing {len(report['models'])})")
        for model in report["models"]:
            print(f"  {model}")
        if not report["model_count"]:
            print("The server is reachable, but it listed no models.")
        print("No chat was generated. An explicit --chat check is needed to verify generation.")
    else:
        print(f"Completed reply: {report['reply_characters']} characters. Reply text is omitted.")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    started = time.perf_counter()
    report: dict[str, Any] = {"ok": False, "check": "chat" if "--chat" in argv else "models", "provider": None}
    as_json = "--json" in argv
    phase = "configuration"
    exit_code = 2
    session_secrets: tuple[str, ...] = ()
    try:
        load_dotenv(ENV_PATH, override=False)
        args = _parser().parse_args(argv)
        as_json = args.json
        report["check"] = "chat" if args.chat else "models"
        selected: dict[str, str] = {"provider": args.provider or default_provider()}
        if args.model is not None:
            selected["model"] = args.model
        report["provider"] = selected["provider"]
        trusted_token = None
        if selected["provider"] == "chatgpt":
            if os.getenv("JARVIS_REQUIRE_LOGIN", "0") == "1":
                raise ProviderError("Use the signed-in JARVIS interface to check ChatGPT when workspace account login is enabled.", 401)
            import auth_db
            import chatgpt_auth
            auth_db.init_db()
            local_user = auth_db.ensure_local_user()
            trusted_token = chatgpt_auth.get_access_token(local_user)
            session_secrets = (trusted_token,)
        config = resolve_provider(selected, require_model=args.chat, chatgpt_token=trusted_token)
        if config.model:
            report["model"] = config.model
        phase = "provider"
        if args.chat:
            characters = 0
            nonempty = False
            completed = False
            for event in stream_chat(config, [{"role": "user", "content": CHECK_PROMPT}]):
                if event.get("type") == "token":
                    text = event.get("content", "")
                    if isinstance(text, str):
                        characters += len(text)
                        nonempty = nonempty or bool(text.strip())
                elif event.get("type") == "done":
                    completed = True
                elif event.get("type") == "error":
                    raise ProviderError("The provider reported an error before completing the check.", 502)
            if not completed or not nonempty:
                raise ProviderError("The provider did not return a complete, nonempty reply.", 502)
            report["reply_characters"] = characters
        else:
            models = list_models(config)
            report["model_count"] = len(models)
            report["models"] = [model["id"] for model in models[:MODEL_PREVIEW_LIMIT]]
        report["ok"] = True
        exit_code = 0
    except ProviderError as error:
        exit_code = 2 if phase == "configuration" else 1
        report["error"] = {"kind": phase, "message": error.message, "http_status": error.status_code}
    except ValueError:
        report["error"] = {
            "kind": "configuration",
            "message": "Invalid arguments. Run --help for supported options. Keep API keys in .env or environment variables.",
        }
        exit_code = 2
    except KeyboardInterrupt:
        report["error"] = {"kind": "interrupted", "message": "The connection check was interrupted."}
        exit_code = 130
    except Exception:
        # Unexpected exceptions can contain URLs, credentials or response bodies.
        # Keep the shareable report useful without printing those details.
        report["error"] = {"kind": "runtime", "message": "The check could not finish. Confirm your configuration and installed dependencies."}
        exit_code = 1
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    report["exit_code"] = exit_code
    _print_report(report, as_json, session_secrets)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
