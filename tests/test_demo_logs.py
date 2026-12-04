"""No sign-in token reaches a server log line (made-up tokens; nothing leaves 127.0.0.1)."""

import logging
import logging.config
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from uvicorn.logging import AccessFormatter
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from demo_server import logs
from demo_server.app import create_app
from demo_server.seed import Settings

FAKE = "made-up-token-1234567890"


class Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


@pytest.fixture
def uvicorn_lines() -> Iterator[Lines]:
    """What uvicorn's own loggers print, whatever handlers an earlier test left on them."""
    handler, loggers = Lines(), [logging.getLogger(n) for n in logs.UVICORN_LOGGERS]
    levels = [lg.level for lg in loggers]
    for lg in loggers:
        for found in [f for f in lg.filters if isinstance(f, logs.NoQueryStrings)]:
            lg.removeFilter(found)  # each test shows who installs it
        lg.addHandler(handler)
        lg.setLevel(logging.INFO)
    yield handler
    for lg, level in zip(loggers, levels, strict=True):
        lg.removeHandler(handler)
        lg.setLevel(level)


def test_uvicorn_lines_keep_the_path_and_drop_the_query(uvicorn_lines: Lines) -> None:
    logs.install()
    logs.install()  # twice is still one filter
    error, access = (logging.getLogger(n) for n in logs.UVICORN_LOGGERS)
    assert sum(isinstance(f, logs.NoQueryStrings) for f in error.filters) == 1
    error.info('%s - "WebSocket %s" 403', "127.0.0.1:5000", f"/ws?token={FAKE}")
    error.info(f"no args: /ws?token={FAKE}")
    access.info(
        '%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", f"/x?a=1&token={FAKE}", "1.1", 200
    )
    args = ("c", "GET", f"/x?t={FAKE}", "1.1", 200)
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, "", 0, '%s "%s %s" %s %d', args, None
    )
    assert access.filter(record)
    formatted = AccessFormatter("%(request_line)s %(status_code)s").format(record)
    assert formatted.startswith("GET /x?[redacted] HTTP/1.1")  # the formatter still unpacks it
    assert all(FAKE not in line for line in uvicorn_lines.lines)
    assert uvicorn_lines.lines[0] == '127.0.0.1:5000 - "WebSocket /ws?[redacted]" 403'


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_a_real_server_never_logs_a_socket_token(tmp_path: Path, uvicorn_lines: Lines) -> None:
    settings = Settings(
        data_dir=tmp_path / "demo", warehouse=tmp_path / "none.duckdb", tiles=tmp_path / "t"
    )
    app = create_app(settings)
    # What uvicorn's own log set-up does to these loggers: the filter must survive it.
    named = {n: {"level": "INFO"} for n in logs.UVICORN_LOGGERS}
    logging.config.dictConfig({"version": 1, "disable_existing_loggers": False, "loggers": named})
    for name in logs.UVICORN_LOGGERS:
        logging.getLogger(name).addHandler(uvicorn_lines)  # dictConfig took it off
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, log_level="info")
    running = uvicorn.Server(config)
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if running.started:
                break
            time.sleep(0.02)
        base = f"ws://127.0.0.1:{port}/ws?token="
        with pytest.raises(InvalidStatus):
            connect(base + FAKE).close()  # refused
        login = httpx.post(f"http://127.0.0.1:{port}/api/login", json={"account_id": "student_sam"})
        token = login.json()["token"]
        with connect(base + token) as accepted:
            assert '"hello"' in str(accepted.recv(timeout=5))
    finally:
        running.should_exit = True
        thread.join(timeout=10)
    sockets = [line for line in uvicorn_lines.lines if "WebSocket" in line]
    assert len(sockets) >= 2 and all("/ws?[redacted]" in line for line in sockets)
    assert all(FAKE not in line and token not in line for line in uvicorn_lines.lines)
