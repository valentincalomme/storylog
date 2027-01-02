"""Recipe: async code. The queue for logging, built by ``dictConfig``."""

from __future__ import annotations

import json
import logging
import logging.config
import logging.handlers
import sys

import pytest
from test_recipe_async import SyncContext, SyncFinished, logger

from storylog import bind_context

if sys.version_info < (3, 12):
    pytest.skip("dictConfig can't build a QueueListener yet", allow_module_level=True)

# --8<-- [start:dictconfig]
QUEUED_LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "events": {"()": "storylog.EventFilter"},
        "context": {"()": "storylog.ContextFilter"},
    },
    "formatters": {
        "json": {"()": "storylog.JsonFormatter"},
        "line": {"format": "%(message)s"},
    },
    "handlers": {
        "write": {"class": "logging.StreamHandler", "formatter": "line"},
        "queue": {
            "class": "logging.handlers.QueueHandler",
            "handlers": ["write"],  # dictConfig builds the QueueListener
            "filters": ["events", "context"],
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["queue"]},
}


def start_queued_logging() -> None:
    logging.config.dictConfig(QUEUED_LOGGING)
    queued = logging.getHandlerByName("queue")
    if isinstance(queued, logging.handlers.QueueHandler) and queued.listener:
        queued.listener.start()  # stop it at shutdown, for example with atexit


# --8<-- [end:dictconfig]


def test_dictconfig_builds_the_same_setup(capsys: pytest.CaptureFixture[str]) -> None:
    start_queued_logging()
    queued = logging.getHandlerByName("queue")
    assert isinstance(queued, logging.handlers.QueueHandler)
    assert queued.listener is not None
    try:
        with bind_context(SyncContext(sync_id="s-5")):
            logger.info(SyncFinished(page_count=0))
    finally:
        queued.listener.stop()
    [line] = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert (line["message"], line["sync_id"]) == ("sync.finished", "s-5")
