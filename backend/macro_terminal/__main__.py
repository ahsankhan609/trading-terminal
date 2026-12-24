"""Entry point: python -m macro_terminal"""

import logging
import os
import sys
import threading

import uvicorn

from .api import create_app
from .config import Config


def _exit_when_parent_closes_stdin() -> None:
    """The desktop app holds our stdin open. End of file means it quit or crashed."""

    def watch() -> None:
        while sys.stdin.buffer.read(1):
            pass
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # httpx logs full request URLs at INFO, and some providers put the API key in the URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    if os.environ.get("MT_PARENT_WATCH") == "1":
        _exit_when_parent_closes_stdin()

    config = Config()
    uvicorn.run(create_app(config), host="127.0.0.1", port=config.api_port, access_log=False)


if __name__ == "__main__":
    main()
