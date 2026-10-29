"""Single source of configuration: env vars (.env) + YAML files in config/."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[3]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
DOCS_DIR = DATA_DIR / "docs"
REPORTS_DIR = ROOT / "reports"
EVAL_DIR = ROOT / "eval"

SEED = 42


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(ROOT / ".env"), extra="ignore")

    llm_provider: str = "none"  # none | gemini | groq | openai | anthropic
    llm_model: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""

    database_url: str = f"sqlite:///{ROOT / 'data' / 'app.db'}"
    chroma_dir: str = str(DATA_DIR / "index" / "chroma")
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    retrieval_top_k: int = 6
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def load_yaml(name: str) -> dict[str, Any]:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def assumptions() -> dict[str, Any]:
    return load_yaml("assumptions.yaml")


def risk_config() -> dict[str, Any]:
    return load_yaml("risk_profiling.yaml")


def fund_config() -> dict[str, Any]:
    return load_yaml("fund_selection.yaml")


def guardrail_config() -> dict[str, Any]:
    return load_yaml("guardrails.yaml")


os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
