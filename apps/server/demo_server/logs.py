"""No query string ever reaches a server log line. The app's socket signs in with /ws?token=...,
and uvicorn prints a socket's URL, query included, when it accepts or refuses one (its access log
does the same for requests when it is on). The path stays, so a refused socket is still visible.
"""

import logging
import re

UVICORN_LOGGERS = ("uvicorn.error", "uvicorn.access")
_QUERY = re.compile(r"\?[^\s\"']*")
REDACTED = "?[redacted]"


def redact(text: str) -> str:
    return _QUERY.sub(REDACTED, text)


class NoQueryStrings(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and record.args:
            # Arguments only: uvicorn's access formatter unpacks them by position.
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif not record.args and isinstance(record.msg, str):
            record.msg = redact(record.msg)
        return True


def install() -> None:
    """Idempotent. The filter sits on uvicorn's own loggers, which uvicorn's log set-up keeps."""
    for name in UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(f, NoQueryStrings) for f in logger.filters):
            logger.addFilter(NoQueryStrings())
