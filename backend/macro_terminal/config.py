"""Startup configuration, read from the environment and the project's .env file."""

import os
import tomllib
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()


ICMARKETS_TERMINAL = (
    Path(os.environ.get("ProgramFiles", "")) / "MetaTrader 5 IC Markets Global" / "terminal64.exe"
)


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
    icmarkets_terminal: Path = ICMARKETS_TERMINAL

    prices: bool = True  # tests turn this off, so they never open MT5 or call Yahoo

    news: bool = True  # and this, so they never call a news source

    docker: bool = False  # the main copy: it saves the database, and starts Docker on Windows

    # Only in Docker: where helper.py listens on Windows, and the token that it asks for.
    helper: str = ""
    helper_token: SecretStr = SecretStr("")

    backups: Path = HOME / "Macro Terminal backups"

    models: Path = PROJECT_ROOT / "data" / "models"  # loaded once: FinBERT

    pages: Path | None = None  # the built interface, if this program also serves it

    log_folder: Path | None = None  # of the desktop app: for log lines without a database

    api_host: str = "127.0.0.1"
    api_port: int = 8765
    # The desktop app creates a new token on every launch. Without it, any web page
    # open in a browser on this laptop could call the local API.
    api_token: SecretStr = Field(min_length=16)


class HelperConfig(BaseSettings):
    """What helper.py needs on Windows."""

    model_config = Config.model_config

    helper_port: int = 8766
    web_port: int = 8420
    helper_token: SecretStr = Field(min_length=16)
    backup_folder: Path | None = None  # docker-compose.yml gives the app the same one
    icmarkets_terminal: Path = ICMARKETS_TERMINAL
