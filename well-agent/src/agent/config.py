"""Загрузка локальных настроек агента и окружения MCP."""

import json
import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

from .schemas import BenchContext


_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
_LLM_VARIABLES = ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY")
_SERVER_ENV = {
    "SIMULATOR_NAME", "SIMULATOR_MODEL_PATH", "PYTHONDONTWRITEBYTECODE",
    "COMPUTERNAME", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432",
    "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "WINDIR", "NUMBER_OF_PROCESSORS", "USERDOMAIN",
}


def load_context() -> BenchContext:
    """Прочитать настройки LLM из окружения и well-agent/.env."""
    load_dotenv(_ENV_FILE, override=False, interpolate=False)
    file_values = dotenv_values(_ENV_FILE, interpolate=False)
    settings = {name: os.environ.get(name, file_values.get(name)) for name in _LLM_VARIABLES}
    missing = [name for name, value in settings.items() if not (value or "").strip()]
    if missing:
        raise ValueError(f"Заполните настройки в well-agent/.env или окружении ({', '.join(missing)}).")

    return BenchContext(
        llm_base_url=settings["LLM_BASE_URL"],
        llm_model=settings["LLM_MODEL"],
        llm_api_key=settings["LLM_API_KEY"],
        mcp_timeout_s=120,
        mcp_case_id=os.environ.get("MCP_CASE_ID", file_values.get("MCP_CASE_ID")) or None,
    )


def server_environment() -> dict[str, str]:
    """Передать серверу настройки OLGA и лицензии, исключив настройки LLM."""
    env = {**dotenv_values(_ENV_FILE, interpolate=False), **os.environ}
    extra = {name.strip().upper() for name in (env.get("OLGA_PASSTHROUGH_ENV") or "").split(",")}
    settings = {}
    for name, value in env.items():
        key = name.upper()
        if value is not None and not key.startswith("LLM_") and (
            key.startswith(("OLGA_", "FAKE_OLGA_")) or key in _SERVER_ENV or key in extra or "LICENSE" in key
        ):
            settings[name] = value
    return settings


def load_approval_secret() -> str | None:
    settings = server_environment()
    secret = settings.get("OLGA_APPROVAL_SECRET")
    if not secret and (config_path := settings.get("OLGA_SERVER_CONFIG")):
        path = _ENV_FILE.parent / Path(config_path).expanduser()
        try:
            secret = json.loads(path.read_text(encoding="utf-8")).get("approval_secret")
        except (OSError, ValueError, AttributeError):
            return None
    return secret if isinstance(secret, str) and secret else None
