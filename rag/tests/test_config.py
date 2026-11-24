import pytest

from app.config import ConfigError, get_settings


def test_missing_key_stops_with_clear_message(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(ConfigError, match="OPENROUTER_API_KEY is missing"):
        get_settings().require_key()


def test_key_quotes_and_spaces_are_stripped(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", '  "sk-or-abc"  ')
    get_settings.cache_clear()
    assert get_settings().require_key() == "sk-or-abc"


def test_slug_swap_is_config_only(monkeypatch):
    monkeypatch.setenv("SUMMARY_MODEL", "some/other-model:free")
    get_settings.cache_clear()
    assert get_settings().summary_model == "some/other-model:free"


def test_real_client_refuses_without_key(monkeypatch):
    from app.openrouter import OpenRouterClient
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    get_settings.cache_clear()
    with pytest.raises(ConfigError):
        OpenRouterClient().embed(["hello"])


def test_parse_json_text_handles_fences_and_empty():
    from app.openrouter import parse_json_text
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_text('Sure! {"a": 2} hope that helps') == {"a": 2}
    with pytest.raises(ValueError, match="empty"):
        parse_json_text("   ")
