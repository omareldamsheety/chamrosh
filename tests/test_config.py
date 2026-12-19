"""Environment handling: which provider gets picked, and what fails loudly."""

from __future__ import annotations

import pytest

from chamrosh.config import ConfigError, from_env


def test_openai_is_detected_from_its_key():
    config = from_env({"OPENAI_API_KEY": "sk-test"})
    assert config.provider == "openai"
    assert config.base_url == "https://api.openai.com/v1"
    assert config.model  # a default is filled in


def test_gemini_is_detected_from_its_key():
    config = from_env({"GEMINI_API_KEY": "g-test"})
    assert config.provider == "gemini"


def test_provider_can_be_forced():
    env = {"OPENAI_API_KEY": "sk-test", "GEMINI_API_KEY": "g-test", "CHAMROSH_PROVIDER": "gemini"}
    assert from_env(env).provider == "gemini"


def test_no_key_at_all_is_a_clear_error():
    with pytest.raises(ConfigError) as info:
        from_env({})
    assert "No model provider configured" in str(info.value)


def test_custom_base_url_and_model():
    config = from_env(
        {
            "OPENAI_API_KEY": "x",
            "OPENAI_BASE_URL": "http://localhost:11434/v1/",
            "CHAMROSH_MODEL": "llama3.1",
        }
    )
    assert config.base_url == "http://localhost:11434/v1"
    assert config.model == "llama3.1"


def test_local_endpoint_needs_no_key():
    config = from_env({"OPENAI_BASE_URL": "http://localhost:11434/v1"})
    assert config.provider == "openai" and config.api_key == ""


def test_max_steps_from_env_and_override():
    env = {"OPENAI_API_KEY": "x", "CHAMROSH_MAX_STEPS": "4"}
    assert from_env(env).max_steps == 4
    assert from_env(env, max_steps=9).max_steps == 9


def test_bad_max_steps_falls_back_to_the_default():
    assert from_env({"OPENAI_API_KEY": "x", "CHAMROSH_MAX_STEPS": "lots"}).max_steps == 12


def test_unknown_provider_is_rejected():
    with pytest.raises(ConfigError):
        from_env({"CHAMROSH_PROVIDER": "wat", "OPENAI_API_KEY": "x"})


def test_shell_can_be_enabled_from_the_environment():
    assert from_env({"OPENAI_API_KEY": "x", "CHAMROSH_ALLOW_SHELL": "1"}).allow_shell is True
    assert from_env({"OPENAI_API_KEY": "x"}).allow_shell is False
