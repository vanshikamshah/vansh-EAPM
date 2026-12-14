"""Configuration and secrets.

- YAML files in /config hold every tunable number (no magic numbers in code).
- Secrets come from Streamlit secrets (when deployed) or a local .env file.
  Secret values are never printed or logged; use `mask()` if you must show one.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

try:  # load .env once, if present (local development)
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
except Exception:  # pragma: no cover - dotenv is optional
    pass


@lru_cache(maxsize=None)
def load_yaml(name: str) -> dict:
    """Load config/<name>.yaml as a dict (cached)."""
    with open(CONFIG_DIR / f"{name}.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def app_cfg() -> dict:
    return load_yaml("app")


def path(rel: str) -> Path:
    """Resolve a path from config relative to the project root, creating parent dirs."""
    p = ROOT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = ROOT / app_cfg()["data"]["cache_dir"]
    p.mkdir(parents=True, exist_ok=True)
    return p


def demo_dir() -> Path:
    p = ROOT / app_cfg()["data"]["demo_dir"]
    p.mkdir(parents=True, exist_ok=True)
    return p


def get_secret(name: str) -> str | None:
    """Return a secret from Streamlit secrets (deployed) or environment/.env (local).

    Never log or print the return value.
    """
    try:
        import streamlit as st

        if name in st.secrets:  # raises if no secrets file exists
            val = st.secrets[name]
            return str(val) if val not in (None, "") else None
    except Exception:
        pass
    val = os.environ.get(name)
    return val if val else None


def mask(value: str | None) -> str:
    """Show a secret safely, e.g. 'ab••••yz'."""
    if not value:
        return "(not set)"
    return value[:2] + "••••" + value[-2:] if len(value) > 6 else "••••"


ANGEL_SECRET_NAMES = ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET")


def broker_secrets_present() -> bool:
    return all(get_secret(n) for n in ANGEL_SECRET_NAMES)
