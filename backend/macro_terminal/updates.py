"""Looks once a day whether newer versions exist. It never installs one: that is tested first."""

import asyncio
import json
import re
import tomllib
from typing import TYPE_CHECKING, Any

import httpx
from pydantic import BaseModel

from .config import PROJECT_ROOT, app_version
from .database import Database
from .docker_host import run
from .github import GitHub
from .jobs import Job, JobFailed

if TYPE_CHECKING:
    from .laptop import Laptop

GITHUB = "https://github.com/ahsankhan609/trading-terminal"
PROGRAM = "Macro Terminal"
IMAGE = re.compile(r"image:\s*timescale/timescaledb-ha:(\S+?)@(sha256:[0-9a-f]{64})")
TAG_URL = "https://hub.docker.com/v2/repositories/timescale/timescaledb-ha/tags/"
DOCKER_LINE = re.compile(r"Docker\.DockerDesktop\s+([\d.]+)\s+([\d.]+)")


class Update(BaseModel):
    name: str
    installed: str
    newest: str


def python_packages() -> list[Update]:
    backend = PROJECT_ROOT / "backend"
    code, output = run(
        [
            "uv",
            "pip",
            "list",
            "--outdated",
            "--format",
            "json",
            "--project",
            str(backend),
            "--python",
            str(backend / ".venv"),
        ],
        90,
    )
    if code != 0:
        raise JobFailed("The Python packages could not be checked.")
    # Only the packages that the app itself asks for: the others follow them.
    asked = tomllib.loads((backend / "pyproject.toml").read_text(encoding="utf-8"))
    names = {re.split(r"[\[<>=~! ]", d)[0].lower() for d in asked["project"]["dependencies"]}
    listed = json.loads(output[output.index("[") : output.rindex("]") + 1])
    return [
        Update(name=p["name"], installed=p["version"], newest=p["latest_version"])
        for p in listed
        if p["name"].lower() in names
    ]


def docker_desktop() -> list[Update]:
    _, output = run(
        [
            "winget",
            "list",
            "--id",
            "Docker.DockerDesktop",
            "--exact",
            "--upgrade-available",
            "--accept-source-agreements",
            "--disable-interactivity",
        ],
        60,
    )
    found = DOCKER_LINE.search(output)
    return [Update(name="Docker Desktop", installed=found[1], newest=found[2])] if found else []


async def database_image(client: httpx.AsyncClient) -> list[Update]:
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if (pinned := IMAGE.search(compose)) is None:
        return []
    tag, digest = pinned.groups()
    response = await client.get(TAG_URL + tag)
    response.raise_for_status()
    newest = response.json()
    if newest.get("digest") in (None, digest):
        return []
    return [
        Update(
            name="Database (PostgreSQL and TimescaleDB)",
            installed=digest[7:15],
            newest=f"{newest['digest'][7:15]} of {newest['last_updated'][:10]}",
        )
    ]


def program(github: GitHub) -> list[Update]:
    newest = github.newest()
    return [Update(name=PROGRAM, installed=app_version(), newest=newest[1:])] if newest else []


class Updates(Job):
    id = "updates"
    name = "Look for updates"
    about = "Only looks. Nothing is installed without you"

    def __init__(self, database: Database, github: GitHub, laptop: Laptop) -> None:
        super().__init__(database)
        self._laptop = laptop
        self._github = github

    async def work(self) -> dict[str, Any]:
        self.doing = "Asking for the newest versions"
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            results = await asyncio.gather(
                asyncio.to_thread(program, self._github),
                asyncio.to_thread(self._laptop.newer_programs),
                database_image(client),
                return_exceptions=True,
            )
        failed = [r for r in results if isinstance(r, BaseException)]
        if len(failed) == len(results):
            raise JobFailed("The newest versions could not be found. Is there internet?")
        found = [u for r in results if not isinstance(r, BaseException) for u in r]
        message = f"{len(found)} newer versions exist" if len(found) != 1 else "1 newer version"
        return {
            "message": message if found else "Everything is up to date",
            "updates": [u.model_dump() for u in found],
            "unchecked": len(failed),
        }
