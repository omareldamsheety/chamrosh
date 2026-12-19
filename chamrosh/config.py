"""Configuration, read from environment variables.

Nothing is required except a model provider. Both providers are optional and
only the one you configure is used:

    OpenAI-compatible:  OPENAI_API_KEY, OPENAI_BASE_URL, CHAMROSH_MODEL
    Google Gemini:      GEMINI_API_KEY, CHAMROSH_MODEL

CHAMROSH_PROVIDER picks one explicitly ("openai" or "gemini") when both sets of
variables are present. Without it, Chamrosh picks whichever is configured.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# Defaults only. Set CHAMROSH_MODEL to whatever model your key can use; model
# names change over time and Chamrosh does not pin you to one.
DEFAULT_MODELS = {
    "openai": "gpt-4o-mini",
    "gemini": "gemini-2.5-flash",
}

DEFAULT_BASE_URLS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
}


class ConfigError(Exception):
    """The environment does not describe a usable provider."""


@dataclass
class Config:
    provider: str
    model: str
    api_key: str
    base_url: str
    max_steps: int = 12
    allow_shell: bool = False
    home: Path = field(default_factory=lambda: default_home())

    @property
    def memory_dir(self) -> Path:
        return self.home / "memory"

    @property
    def plugins_dir(self) -> Path:
        return self.home / "plugins"


def default_home() -> Path:
    override = os.environ.get("CHAMROSH_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".chamrosh"


def from_env(
    env: dict | None = None,
    *,
    provider: str | None = None,
    model: str | None = None,
    max_steps: int | None = None,
    allow_shell: bool = False,
) -> Config:
    """Build a Config from the environment, with optional command-line overrides."""
    env = dict(os.environ if env is None else env)

    chosen = (provider or env.get("CHAMROSH_PROVIDER") or "").strip().lower()
    if chosen in ("", "auto"):
        if env.get("OPENAI_API_KEY") or env.get("OPENAI_BASE_URL"):
            chosen = "openai"
        elif env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY"):
            chosen = "gemini"
        else:
            raise ConfigError(
                "No model provider configured.\n"
                "  For an OpenAI-compatible endpoint:\n"
                "    export OPENAI_API_KEY=...            (and OPENAI_BASE_URL if not OpenAI)\n"
                "  For Google Gemini:\n"
                "    export GEMINI_API_KEY=...\n"
                "  Then optionally: export CHAMROSH_MODEL=<model name>"
            )

    if chosen == "openai":
        api_key = env.get("OPENAI_API_KEY", "").strip()
        base_url = (env.get("OPENAI_BASE_URL") or DEFAULT_BASE_URLS["openai"]).strip().rstrip("/")
        # A local endpoint (Ollama, LM Studio, vLLM) may not need a key at all.
        if not api_key and "localhost" not in base_url and "127.0.0.1" not in base_url:
            raise ConfigError(
                "OPENAI_API_KEY is not set. Set it, or point OPENAI_BASE_URL at a "
                "local server that does not need a key."
            )
    elif chosen == "gemini":
        api_key = (env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY") or "").strip()
        if not api_key:
            raise ConfigError("GEMINI_API_KEY is not set.")
        base_url = (env.get("GEMINI_BASE_URL") or DEFAULT_BASE_URLS["gemini"]).strip().rstrip("/")
    else:
        raise ConfigError(
            f"Unknown provider {chosen!r}. Use CHAMROSH_PROVIDER=openai or gemini."
        )

    resolved_model = (model or env.get("CHAMROSH_MODEL") or "").strip()
    if not resolved_model:
        resolved_model = DEFAULT_MODELS[chosen]

    steps = max_steps
    if steps is None:
        raw_steps = env.get("CHAMROSH_MAX_STEPS", "").strip()
        steps = int(raw_steps) if raw_steps.isdigit() else 12
    if steps < 1:
        raise ConfigError("max_steps must be at least 1.")

    home = Path(env.get("CHAMROSH_HOME") or default_home()).expanduser()

    return Config(
        provider=chosen,
        model=resolved_model,
        api_key=api_key,
        base_url=base_url,
        max_steps=steps,
        allow_shell=allow_shell or env.get("CHAMROSH_ALLOW_SHELL", "").lower() in ("1", "true", "yes"),
        home=home,
    )
