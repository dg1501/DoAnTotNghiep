import os
from pathlib import Path
import sys

import dotenv
import pytest


class IsolationError(AssertionError):
    """The test tried to reach a resource outside its fixtures."""


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    patches = pytest.MonkeyPatch()
    config.add_cleanup(patches.undo)
    allowed_databases = set()
    config.smartlearning_test_databases = allowed_databases
    active = True

    def deactivate():
        nonlocal active
        active = False

    config.add_cleanup(deactivate)

    def guard(event, args):
        if not active:
            return
        if event == "open" and isinstance(args[0], (str, bytes)):
            name = Path(os.fsdecode(args[0])).name.casefold()
            if name == ".env" or name.startswith(".env."):
                raise IsolationError("Reading dotenv files is blocked")
        if event == "sqlite3.connect" and args[0] not in allowed_databases:
            raise IsolationError("SQLite connections require the temporary database fixture")
        if event == "socket.connect":
            # asyncio's Windows ProactorEventLoop creates an in-process
            # socketpair on loopback when FastAPI TestClient starts. Permit
            # only that local transport; all non-loopback connects remain
            # blocked so tests cannot reach real services.
            address = args[1] if len(args) > 1 else None
            host = address[0] if isinstance(address, tuple) and address else None
            if host in {"127.0.0.1", "::1", "localhost"}:
                return
            raise IsolationError("External services require a test mock")
        if event in {"socket.sendto", "socket.getaddrinfo"}:
            raise IsolationError("External services require a test mock")
        if event in {"subprocess.Popen", "os.system", "os.startfile", "os.exec", "os.spawn"}:
            raise IsolationError("External processes require a test mock")

    sys.addaudithook(guard)
    patches.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    fake_config = {
        "SMARTLEARNING_AUTH_MODE": "openedx_oauth",
        "OPENEDX_URL": "http://openedx.invalid",
        "OPENEDX_CLIENT_ID": "test-client",
        "OPENEDX_CLIENT_SECRET": "test-client-secret",
        "OPENEDX_REDIRECT_URI": "http://testserver/auth/callback",
        "SMARTLEARNING_FRONTEND_URL": "http://frontend.invalid/",
        "SMARTLEARNING_SESSION_SECRET": "test-only-session-secret-at-least-32-characters",
        "SMARTLEARNING_AI_MODE": "DEMO",
        "SMARTLEARNING_GEMINI_MODEL": "test-model",
        "SMARTLEARNING_N8N_WEBHOOK_URL": "http://n8n.invalid/webhook/test",
        "SMARTLEARNING_N8N_WEBHOOK_SECRET": "test-webhook-secret",
        "SL_ORA_PROVIDER": "local_test",
    }
    for name, value in fake_config.items():
        patches.setenv(name, value)
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        patches.delenv(name, raising=False)

    # Probe the audit hook before importing any application module, including in collect-only.
    probes = {
        "open": (".env", "r", 0),
        "sqlite3.connect": ("blocked-probe.sqlite3",),
        "socket.connect": (),
        "socket.sendto": (),
        "socket.getaddrinfo": (),
        "subprocess.Popen": (),
    }
    for event, args in probes.items():
        try:
            sys.audit(event, *args)
        except IsolationError:
            continue
        raise pytest.UsageError(f"SmartLearning test isolation failed for {event}")
    if dotenv.load_dotenv(".env") is not False:
        raise pytest.UsageError("SmartLearning failed to disable dotenv loading")


@pytest.fixture
def temporary_sqlite(tmp_path, monkeypatch, pytestconfig):
    import assessment_history

    database = tmp_path / "assessment_history.sqlite3"
    allowed_databases = pytestconfig.smartlearning_test_databases
    allowed_databases.update((database, os.fspath(database), os.fsencode(database)))
    monkeypatch.setattr(assessment_history, "DB_PATH", database)
    try:
        assessment_history.initialize()
        yield database
    finally:
        allowed_databases.difference_update((database, os.fspath(database), os.fsencode(database)))
