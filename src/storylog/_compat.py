"""What storylog needs to work on Python 3.11, where `logging` ignores a changed record.

Since Python 3.12, a logging filter can return another record for the handler to use.
``EventFilter`` and ``ContextFilter`` rely on that: they return a copy, so that other
handlers still get the original event. Python 3.11 sees the copy as a plain "yes" and
writes the original, without the fields. So on 3.11 only, importing storylog gives
``logging`` the rule of 3.12. Filters that return a bool work as they always did.

To drop Python 3.11, raise ``requires-python`` and Ruff's ``target-version``. Ruff then
reports the check below as outdated (UP036), and this module can go.
"""

from __future__ import annotations

import logging
import sys
from typing import Any, TypeAlias

__all__ = ["FilterResult"]

if sys.version_info < (3, 12):
    # The type stubs for 3.11 only let a filter return a bool, so type checkers would reject
    # storylog's filters, also in the code of users. Any is accepted there.
    FilterResult: TypeAlias = Any

    def _filter(self: logging.Filterer, record: logging.LogRecord) -> Any:
        filters: list[Any] = self.filters  # an object with a `filter` method, or a function
        for each in filters:
            result: Any = each.filter(record) if hasattr(each, "filter") else each(record)
            if not result:
                return False
            if isinstance(result, logging.LogRecord):
                record = result
        return record

    def _handle(self: logging.Handler, record: logging.LogRecord) -> Any:
        result: Any = self.filter(record)
        if result:
            # A subclass can have a `filter` of its own that still returns a bool.
            accepted = result if isinstance(result, logging.LogRecord) else record
            self.acquire()
            try:
                self.emit(accepted)
            finally:
                self.release()
        return result

    def _handle_in_logger(self: logging.Logger, record: logging.LogRecord) -> None:
        if self.disabled:
            return
        result: Any = self.filter(record)
        if result:
            self.callHandlers(result if isinstance(result, logging.LogRecord) else record)

    logging.Filterer.filter = _filter
    logging.Handler.handle = _handle
    logging.Logger.handle = _handle_in_logger
else:
    FilterResult: TypeAlias = bool | logging.LogRecord
