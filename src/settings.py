from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
SITE_DIR = ROOT / "site"
TEMPLATE_DIR = ROOT / "templates"


def _load_dotenv() -> None:
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    value = env(name, "1" if default else "0").lower()
    return value in {"1", "true", "yes", "on"}


MASK_CONTACT = env_bool("MASK_CONTACT", True)
LLM_API_KEY = env("LLM_API_KEY")
LLM_BASE_URL = env("LLM_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
LLM_MODEL = env("LLM_MODEL", "deepseek-chat")
LLM_TOP_N = int(env("LLM_TOP_N", "12") or 12)
FEISHU_WEBHOOK = env("FEISHU_WEBHOOK")
PUBLIC_BASE_URL = env("PUBLIC_BASE_URL", "").rstrip("/")
REQUEST_DELAY = float(env("REQUEST_DELAY", "1.2") or 1.2)

for _dir in (DATA_DIR, SITE_DIR):
    _dir.mkdir(parents=True, exist_ok=True)
