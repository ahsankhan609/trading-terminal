"""What the start screen shows of the outside world. The interface keeps it on the laptop."""

from fastapi import FastAPI
from pydantic import BaseModel

from .photos import Answer, Photos
from .sayings import Saying, Sayings


class Used(BaseModel):
    download: str


def add_routes(app: FastAPI, photos: Photos | None = None, sayings: Sayings | None = None) -> None:
    photos, sayings = photos or Photos(), sayings or Sayings()

    @app.get("/start/sayings")
    async def quotes() -> list[Saying]:
        """Reads Wikiquote the first time, which takes some seconds."""
        return await sayings.read()

    @app.get("/start/photo")
    async def photo() -> Answer:
        return await photos.new()

    @app.post("/start/photo/used")
    async def photo_used(used: Used) -> bool:
        return await photos.used(used.download)
