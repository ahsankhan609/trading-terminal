"""Entry point: python -m macro_terminal"""

import logging
import os
import secrets
import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import keyring
import uvicorn

from .api import brokers_for, create_app
from .config import PROJECT_ROOT, Config, app_version
from .docker_host import DockerHost
from .far import Far, FarKeyring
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

    # A browser gets it with the page. The desktop app and the tests give their own.
    os.environ.setdefault("MT_API_TOKEN", secrets.token_hex(24))
    config = Config()
    far = Far(config.helper, config.helper_token.get_secret_value()) if config.helper else None
    if far:
        keyring.set_keyring(FarKeyring(far))
    brokers = brokers_for(config, far)
    host = DockerHost(PROJECT_ROOT) if config.docker and not far else None
    book = Logbook(config.log_folder)
    logging.getLogger("macro_terminal").addHandler(book)
    book.started(app_version())

    def close_programs() -> None:
        """MetaTrader 5, the database and Docker, if they were started here."""
        for broker in brokers:
            broker.give_up()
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
        create_app(config, brokers, host, book, far),
        host=config.api_host,
        port=config.api_port,
        access_log=False,
        timeout_graceful_shutdown=5,  # an open page never ends its connection by itself
    )
    if far:  # Docker stopped it. MetaTrader 5 stays open for the next start
        book.ended()


if __name__ == "__main__":
    main()
