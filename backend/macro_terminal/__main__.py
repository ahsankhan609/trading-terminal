"""Entry point: python -m macro_terminal"""

import logging
import os
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import uvicorn

from .api import brokers_for, create_app
from .config import PROJECT_ROOT, Config, app_version
from .docker_host import DockerHost
from .logbook import Logbook


def _exit_when_parent_closes_stdin(clean_up: Callable[[], None]) -> None:
    """The desktop app holds our stdin open. End of file means it quit or crashed."""

    def watch() -> None:
        while sys.stdin.buffer.read(1):
            pass
        try:
            clean_up()
        finally:
            os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # httpx logs full request URLs at INFO, and some providers put the API key in the URL.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    config = Config()
    brokers = brokers_for(config)
    host = DockerHost(PROJECT_ROOT) if config.docker else None
    book = Logbook(config.log_folder)
    logging.getLogger("macro_terminal").addHandler(book)
    book.started(app_version())

    def close_programs() -> None:
        """MetaTrader 5, the database and Docker, if they were started here."""
        programs = [broker.program.close for broker in brokers]
        if host:
            programs.append(host.stop)
        try:
            with ThreadPoolExecutor() as pool:  # together, because each can take 20 seconds
                list(pool.map(lambda close: close(), programs))
        finally:
            book.ended()

    if os.environ.get("MT_PARENT_WATCH") == "1":
        _exit_when_parent_closes_stdin(close_programs)

    uvicorn.run(
        create_app(config, brokers, host, book),
        host="127.0.0.1",
        port=config.api_port,
        access_log=False,
    )


if __name__ == "__main__":
    main()
