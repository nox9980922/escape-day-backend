import pytest

import settings

BASE = {
    "ALLOWED_ORIGINS": "http://localhost:5173, https://escape-day.example.workers.dev",
    "ALLOWED_EMAILS": "Alice@Example.com,bob@example.com",
    "DATABASE_URL": "postgresql://u:p@host/db",
    "GOOGLE_CLIENT_ID": "abc.apps.googleusercontent.com",
}


def test_minimal_env_uses_defaults():
    config = settings.load(BASE)
    assert config.allowed_origins == ("http://localhost:5173", "https://escape-day.example.workers.dev")
    assert config.allowed_emails == frozenset({"alice@example.com", "bob@example.com"})
    assert config.daily_google_calls_per_user == 400
    assert config.maps_server_key == "" and config.job_token == ""


@pytest.mark.parametrize("name", ["ALLOWED_ORIGINS", "ALLOWED_EMAILS", "DATABASE_URL", "GOOGLE_CLIENT_ID"])
def test_required_values(name):
    env = {k: v for k, v in BASE.items() if k != name}
    with pytest.raises(settings.ConfigError, match=name):
        settings.load(env)


def test_quoted_value_is_rejected():
    with pytest.raises(settings.ConfigError, match="引號"):
        settings.load({**BASE, "DATABASE_URL": '"postgresql://u:p@host/db"'})


@pytest.mark.parametrize("origin", ["https://example.com/", "example.com", "https://example.com/app"])
def test_bad_origin(origin):
    with pytest.raises(settings.ConfigError, match="ALLOWED_ORIGINS"):
        settings.load({**BASE, "ALLOWED_ORIGINS": origin})


def test_bad_email():
    with pytest.raises(settings.ConfigError, match="不像 email"):
        settings.load({**BASE, "ALLOWED_EMAILS": "not-an-email"})


def test_int_range():
    with pytest.raises(settings.ConfigError, match="DAILY_GOOGLE_CALLS_PER_USER"):
        settings.load({**BASE, "DAILY_GOOGLE_CALLS_PER_USER": "5"})
    with pytest.raises(settings.ConfigError, match="不是整數"):
        settings.load({**BASE, "SESSION_IDLE_DAYS": "ten"})
