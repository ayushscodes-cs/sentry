"""Application configuration, multi-provider routing (Groq / Google / OpenRouter), and model pricing."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

_RUNTIME_OVERRIDE_KEYS = {
    "OFFLINE_MOCK_LLM",
    "ACTIVE_PROVIDER",
    "AGENT_PROFILE",
    "APP_RELEASE",
    "SENTRY_ENVIRONMENT",
    "MCP_SERVER_URL",
    "GRIDGUARD_DB_PATH",
}


def _sync_dotenv() -> None:
    """Load `.env` so updated local API keys override stale OS env vars while preserving CLI/test runtime overrides."""
    load_dotenv(override=False)
    env_path = Path(".env")
    if env_path.exists():
        for k, v in dotenv_values(env_path).items():
            if v is not None and k not in _RUNTIME_OVERRIDE_KEYS:
                os.environ[k] = v


_sync_dotenv()


# Approximate USD per 1M tokens (input, output) for local cost reporting alongside Sentry's estimates
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.15, 0.75),
    "openai/gpt-oss-20b": (0.10, 0.50),
    "qwen/qwen3.8-27b": (0.20, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3.5-flash": (0.20, 0.80),
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3-flash-preview": (0.20, 0.80),
    "gemini-3.1-flash-lite": (0.10, 0.40),
    "gemma-4-31b-it": (0.10, 0.30),
    "google/gemma-4-31b-it:free": (0.0, 0.0),
    "google/gemma-4-26b-a4b-it:free": (0.0, 0.0),
    "nvidia/nemotron-3.5-lightning:free": (0.0, 0.0),
    "z-ai/glm-5.3:free": (0.0, 0.0),
    "mock-gridguard-model": (0.0, 0.0),
}

PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "primary_env": "GROQ_PRIMARY_MODEL",
        "secondary_env": "GROQ_SECONDARY_MODEL",
        "default_primary": "openai/gpt-oss-120b",
        "default_secondary": "openai/gpt-oss-20b",
    },
    "google": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "key_env": "GEMINI_API_KEY",
        "primary_env": "GEMINI_PRIMARY_MODEL",
        "secondary_env": "GEMINI_SECONDARY_MODEL",
        "default_primary": "gemini-3.5-flash",
        "default_secondary": "gemini-3.5-flash-lite",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "primary_env": "OPENROUTER_PRIMARY_MODEL",
        "secondary_env": "OPENROUTER_SECONDARY_MODEL",
        "default_primary": "google/gemma-4-31b-it:free",
        "default_secondary": "google/gemma-4-26b-a4b-it:free",
    },
}


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Compute estimated USD cost for a single LLM call."""
    key = model.lower().strip()
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(key, (0.15, 0.60))
    return round((input_tokens * in_rate + output_tokens * out_rate) / 1_000_000, 6)


@dataclass
class Settings:
    sentry_dsn: str = ""
    sentry_environment: str = "development"
    app_release: str = "gridguard@1.0.0"
    sentry_org_slug: str = ""
    sentry_project_slug: str = ""

    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_provider_name: str = "groq"

    primary_model: str = "openai/gpt-oss-120b"
    secondary_model: str = "openai/gpt-oss-20b"

    agent_profile: str = "v1"
    db_path: str = "./data/gridguard.db"
    offline_mock_llm: bool = False

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def trace_url(self, trace_id: str | None) -> str | None:
        if not trace_id or not self.sentry_org_slug:
            return None
        return f"https://{self.sentry_org_slug}.sentry.io/explore/traces/trace/{trace_id}/"

    def conversation_url(self, conversation_id: str | None) -> str | None:
        if not conversation_id or not self.sentry_org_slug:
            return None
        return f"https://{self.sentry_org_slug}.sentry.io/explore/agents/conversations/{conversation_id}/"


def get_settings(provider_override: str | None = None) -> Settings:
    """Load active provider settings cleanly from environment (supports groq, google, openrouter)."""
    _sync_dotenv()
    active = (provider_override or os.getenv("ACTIVE_PROVIDER") or os.getenv("LLM_PROVIDER_NAME") or "groq").strip().lower()

    if active in PROVIDER_DEFAULTS:
        pdef = PROVIDER_DEFAULTS[active]
        api_key = os.getenv(pdef["key_env"], "").strip() or os.getenv("LLM_API_KEY", "").strip()
        base_url = os.getenv(f"{active.upper()}_BASE_URL", pdef["base_url"]).strip()
        primary_model = os.getenv(pdef["primary_env"], "").strip() or pdef["default_primary"]
        secondary_model = os.getenv(pdef["secondary_env"], "").strip() or pdef["default_secondary"]
    else:
        api_key = os.getenv("LLM_API_KEY", "").strip()
        base_url = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").strip()
        primary_model = os.getenv("PRIMARY_MODEL", "openai/gpt-oss-120b").strip()
        secondary_model = os.getenv("SECONDARY_MODEL", "openai/gpt-oss-20b").strip()

    return Settings(
        sentry_dsn=os.getenv("SENTRY_DSN", "").strip(),
        sentry_environment=os.getenv("SENTRY_ENVIRONMENT", "development").strip(),
        app_release=os.getenv("APP_RELEASE", "gridguard@1.0.0").strip(),
        sentry_org_slug=os.getenv("SENTRY_ORG_SLUG", "").strip(),
        sentry_project_slug=os.getenv("SENTRY_PROJECT_SLUG", "").strip(),
        llm_base_url=base_url,
        llm_api_key=api_key,
        llm_provider_name=active,
        primary_model=primary_model,
        secondary_model=secondary_model,
        agent_profile=os.getenv("AGENT_PROFILE", "v1").strip().lower(),
        db_path=os.getenv("GRIDGUARD_DB_PATH", "./data/gridguard.db").strip(),
        offline_mock_llm=os.getenv("OFFLINE_MOCK_LLM", "false").strip().lower() in ("1", "true", "yes"),
    )


def list_configured_providers() -> list[dict[str, str | bool]]:
    """Return available providers and whether their API key is configured (never exposes secret values)."""
    out: list[dict[str, str | bool]] = []
    for name, pdef in PROVIDER_DEFAULTS.items():
        has_key = bool(os.getenv(pdef["key_env"], "").strip())
        out.append(
            {
                "provider": name,
                "configured": has_key,
                "primary_model": os.getenv(pdef["primary_env"], pdef["default_primary"]),
                "secondary_model": os.getenv(pdef["secondary_env"], pdef["default_secondary"]),
            }
        )
    return out
