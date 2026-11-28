"""CLI diagnostics use mocked HTTP; these tests never call a real provider."""
from __future__ import annotations

import json

import httpx
import pytest

import check_connection as checker


@pytest.fixture(autouse=True)
def no_developer_dotenv(monkeypatch):
    monkeypatch.setattr(checker, "load_dotenv", lambda *args, **kwargs: False)


def run_json(capsys, *args):
    status = checker.main([*args, "--json"])
    captured = capsys.readouterr()
    assert not captured.err
    report = json.loads(captured.out)
    assert report["exit_code"] == status
    assert isinstance(report["elapsed_seconds"], (int, float))
    assert report["elapsed_seconds"] >= 0
    return status, report, captured.out


def test_ollama_only_lists_models_without_chat(mock_provider, capsys):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"models": [{"name": "test-b"}, {"name": "test-a"}]})

    mock_provider(handler)
    status, report, _ = run_json(capsys, "--provider", "ollama")
    assert status == 0
    assert report["ok"] is True
    assert report["check"] == "models"
    assert report["models"] == ["test-a", "test-b"]
    assert len(requests) == 1
    assert requests[0].method == "GET"
    assert str(requests[0].url) == "http://localhost:11434/api/tags"


def test_cloud_models_use_environment_key_and_redact_report(monkeypatch, mock_provider, capsys):
    secret = "private-test-credential-never-print"
    monkeypatch.setenv("JARVIS_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", secret)
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": [{"id": "model-" + secret}], "debug": "private upstream body"})

    mock_provider(handler)
    status, report, output = run_json(capsys)
    assert status == 0
    assert report["provider"] == "groq"
    assert requests[0].headers["Authorization"] == "Bearer " + secret
    assert secret not in output
    assert "private upstream body" not in output
    assert report["models"] == ["model-[redacted]"]


def test_explicit_chat_verifies_completion_without_printing_text(monkeypatch, mock_provider, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "private-test-key")
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=(
            'data: {"choices":[{"delta":{"content":"Connection works."}}]}\n\n'
            'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
            'data: [DONE]\n\n'
        ))

    mock_provider(handler)
    status, report, output = run_json(capsys, "--chat", "--provider", "groq", "--model", "test-chat")
    assert status == 0
    assert report["check"] == "chat"
    assert report["model"] == "test-chat"
    assert report["reply_characters"] == len("Connection works.")
    assert len(requests) == 1
    assert requests[0].method == "POST"
    assert str(requests[0].url).endswith("/chat/completions")
    assert json.loads(requests[0].content)["model"] == "test-chat"
    assert "Connection works." not in output
    assert checker.CHECK_PROMPT not in output
    assert "private-test-key" not in output


@pytest.mark.parametrize("args", [("--provider", "ollama", "--chat"), ("--provider", "groq")])
def test_missing_model_or_key_is_setup_failure(capsys, args):
    status, report, _ = run_json(capsys, *args)
    assert status == 2
    assert report["ok"] is False
    assert report["error"]["kind"] == "configuration"


def test_unreachable_ollama_reports_failure_without_exception_details(mock_provider, capsys):
    def handler(request):
        raise httpx.ConnectError("private host and request details", request=request)

    mock_provider(handler)
    status, report, output = run_json(capsys, "--provider", "ollama")
    assert status == 1
    assert report["ok"] is False
    assert report["error"]["http_status"] == 503
    assert "Ollama" in report["error"]["message"]
    assert "private host and request details" not in output


def test_rejected_key_does_not_print_upstream_body(monkeypatch, mock_provider, capsys):
    monkeypatch.setenv("GROQ_API_KEY", "private-test-key")
    mock_provider(lambda request: httpx.Response(401, json={"error": "private-test-key: private upstream details"}))
    status, report, output = run_json(capsys, "--provider", "groq")
    assert status == 1
    assert report["error"]["kind"] == "provider"
    assert report["error"]["http_status"] == 401
    assert "private-test-key" not in output
    assert "private upstream details" not in output


@pytest.mark.parametrize("events", [
    [{"type": "token", "content": "Partial"}],
    [{"type": "token", "content": " "}, {"type": "done"}],
])
def test_chat_requires_nonempty_text_and_completion(monkeypatch, capsys, events):
    monkeypatch.setattr(checker, "stream_chat", lambda *args: iter(events))
    status, report, output = run_json(capsys, "--provider", "ollama", "--chat", "--model", "test-local")
    assert status == 1
    assert report["ok"] is False
    assert "Partial" not in output


def test_key_arguments_are_rejected_without_echoing_values(capsys):
    status, report, output = run_json(capsys, "--api-key", "secret-mistakenly-passed-as-argument")
    assert status == 2
    assert report["error"]["kind"] == "configuration"
    assert "secret-mistakenly-passed-as-argument" not in output


def test_unexpected_exception_and_interrupt_have_safe_exit_statuses(monkeypatch, capsys):
    for failure, expected in [(RuntimeError("private body and secret"), 1), (KeyboardInterrupt(), 130)]:
        def fail(*args):
            raise failure

        monkeypatch.setattr(checker, "list_models", fail)
        status, report, output = run_json(capsys, "--provider", "ollama")
        assert status == expected
        assert report["ok"] is False
        assert "private body and secret" not in output


def test_loads_project_dotenv_without_overriding_shell(monkeypatch, mock_provider, capsys):
    calls = []

    def load_env(path, override):
        calls.append((path, override))
        monkeypatch.setenv("JARVIS_PROVIDER", "ollama")
        monkeypatch.setenv("OLLAMA_MODEL", "configured-local")

    monkeypatch.setattr(checker, "load_dotenv", load_env)
    mock_provider(lambda request: httpx.Response(200, content='{"message":{"content":"OK"},"done":true}\n'))
    status, report, _ = run_json(capsys, "--chat")
    assert status == 0
    assert report["model"] == "configured-local"
    assert calls == [(checker.ENV_PATH, False)]


def test_text_report_explains_metadata_only_check(mock_provider, capsys):
    mock_provider(lambda request: httpx.Response(200, json={"models": []}))
    assert checker.main(["--provider", "ollama"]) == 0
    output = capsys.readouterr().out
    assert "server is reachable" in output
    assert "No chat was generated" in output


def test_default_checker_uses_ollama_without_an_account(mock_provider, capsys):
    mock_provider(lambda request: httpx.Response(200, json={"models": []}))
    status, report, output = run_json(capsys)
    assert status == 0
    assert report["provider"] == "ollama"
    assert "access_token" not in output


def test_obsolete_workspace_login_setting_does_not_block_cli(monkeypatch, mock_provider, capsys):
    monkeypatch.setenv("JARVIS_REQUIRE_LOGIN", "1")
    mock_provider(lambda request: httpx.Response(200, json={"models": []}))
    status, report, _ = run_json(capsys)
    assert status == 0
    assert report["provider"] == "ollama"


def test_removed_chatgpt_cli_provider_is_rejected(capsys):
    status, report, _ = run_json(capsys, "--provider", "chatgpt")
    assert status == 2
    assert report["error"]["kind"] == "configuration"
