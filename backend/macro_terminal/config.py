"""Startup configuration, read from the environment and the project's .env file."""

import os
import tomllib
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def app_version() -> str:
    project = (PROJECT_ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    return tomllib.loads(project)["project"]["version"]


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MT_", env_file=PROJECT_ROOT / ".env", extra="ignore"
    )

    db_host: str = "127.0.0.1"
    db_port: int = 5434
    db_name: str = "macro_terminal"
    db_user: str = "macro"
    db_password: SecretStr

    # MT_ICMARKETS_TERMINAL in .env overrides this if MT5 is installed somewhere else.
    icmarkets_terminal: Path = (
        Path(os.environ["ProgramFiles"]) / "MetaTrader 5 IC Markets Global" / "terminal64.exe"
    )

    prices: bool = True  # tests turn this off, so they never open MT5 or call Yahoo

    news: bool = True  # and this, so they never call a news source

    docker: bool = False  # the desktop app turns this on: start Docker when it is needed

    log_folder: Path | None = None  # of the desktop app: for log lines without a database

    api_port: int = 8765
    # The desktop app creates a new token on every launch. Without it, any web page
    # open in a browser on this laptop could call the local API.
    api_token: SecretStr = Field(min_length=16)
