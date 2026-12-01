"""The in-memory log ring the support bundle reads. Nothing is written to disk; the lines are lost at shutdown. No ComfyUI imports."""
from __future__ import annotations

import logging
import traceback
from collections import deque
from datetime import datetime, timezone

RING_LINES = 2000
TRACEBACK_LINES = 20


class LogRing(logging.Handler):
    """The last records of one logger tree as formatted lines. It does not change the logger's level or what other handlers print."""

    def __init__(self, size: int = RING_LINES):
        super().__init__()
        self.lines: deque[str] = deque(maxlen=size)

    def format(self, record: logging.LogRecord) -> str:
        stamp = datetime.fromtimestamp(record.created, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        text = f"{stamp} {record.levelname} {record.name}: {record.getMessage()}"
        if record.exc_info:
            trace = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n").splitlines()
            text += "\n" + "\n".join(trace[-TRACEBACK_LINES:])
        return text

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:
            self.handleError(record)

    def text(self) -> list[str]:
        """The lines, oldest first."""
        return list(self.lines)


def install(logger: logging.Logger) -> LogRing:
    """The ring of this logger, attached once per process however many contexts are made."""
    ring = next((handler for handler in logger.handlers if isinstance(handler, LogRing)), None)
    if ring is None:
        ring = LogRing()
        logger.addHandler(ring)
    return ring
