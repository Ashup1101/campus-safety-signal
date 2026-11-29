"""Official alert emails (`email`): a mailbox subscribed directly to the campus alert list.

A message is an alert only if its single From address is on the source's allowlist AND the
receiving server's own Authentication-Results header (the first one whose authserv-id is the
trusted host from config) shows dkim=pass for the sender's domain. Headers added further down
the chain are ignored: anyone can write them. Text is the text/plain part verbatim (else HTML
reduced to text); id is the Message-ID; time is the Date header.
"""

import asyncio
import email
import email.policy
import imaplib
import logging
import os
import re
import ssl
from collections import Counter
from collections.abc import Mapping, Sequence
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any, Protocol

from campus_safety import fetch
from campus_safety.official.alerts import SourceKind
from campus_safety.official.common import Item, MissingSecretError, PollingSource, html_to_text

log = logging.getLogger(__name__)
EMAIL_STATUS = "Alert"  # mail carries no status word of its own
_DKIM = re.compile(r"^\s*dkim\s*=\s*(\w+)\b(.*)$", re.IGNORECASE | re.DOTALL)
_DOMAIN = re.compile(r"\bheader\.(?:d|i)\s*=\s*@?([A-Za-z0-9.-]+)", re.IGNORECASE)


class EmailRejected(ValueError):
    """Not an alert; kind is one of sender, untrusted_results, dkim, layout."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


def _sender(message: EmailMessage, allowed: Sequence[str]) -> str:
    addresses = [a for _, a in getaddresses(message.get_all("From", [])) if a]
    if len(addresses) != 1 or addresses[0].lower() not in {a.lower() for a in allowed}:
        raise EmailRejected("sender")
    return addresses[0].lower()


def _dkim_passes(message: EmailMessage, trusted_host: str, domain: str) -> bool:
    for header in message.get_all("Authentication-Results", []):
        authserv, _, results = str(header).partition(";")
        if authserv.split()[:1] != [trusted_host.lower()]:  # authserv-id [version]
            continue
        for result in results.split(";"):
            found = _DKIM.match(result)
            if found and found.group(1).lower() == "pass":
                signed = _DOMAIN.search(found.group(2))
                if signed and signed.group(1).lower().rstrip(".") == domain:
                    return True
        return False  # only the receiving server's own (first trusted) header counts
    raise EmailRejected("untrusted_results")


def _text(message: EmailMessage) -> str:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        raise EmailRejected("layout")
    content = body.get_content()
    if not isinstance(content, str):
        raise EmailRejected("layout")
    text = content.strip() if body.get_content_subtype() == "plain" else html_to_text(content)
    if not text:
        raise EmailRejected("layout")
    return text


def parse(raw: bytes, allowed_senders: Sequence[str], trusted_host: str) -> Item:
    """The alert in one raw message; raises EmailRejected with the reason kind."""
    message = email.message_from_bytes(raw, policy=email.policy.default)
    if not isinstance(message, EmailMessage):
        raise EmailRejected("layout")
    trusted_host = trusted_host.lower()
    sender = _sender(message, allowed_senders)
    if not _dkim_passes(message, trusted_host, sender.rsplit("@", 1)[1]):
        raise EmailRejected("dkim")
    message_id = str(message.get("Message-ID", "")).strip().strip("<>")
    try:
        sent = parsedate_to_datetime(str(message.get("Date", "")))
    except (TypeError, ValueError, IndexError) as e:
        raise EmailRejected("layout") from e
    if not message_id or sent.tzinfo is None:
        raise EmailRejected("layout")
    return Item(message_id, _text(message), sent, EMAIL_STATUS)


class MailClient(Protocol):
    def unseen(self) -> list[tuple[str, bytes]]:
        """(uid, raw message) for every unseen message, without marking any as seen."""
        ...

    def mark_seen(self, uids: Sequence[str]) -> None: ...


class ImapMailbox:
    """IMAP over TLS (certificate checked). One short connection per call; read with
    BODY.PEEK so nothing is marked seen until mark_seen."""

    def __init__(self, host: str, port: int, username: str, password: str, folder: str) -> None:
        self._login = (host, port, username, password, folder)

    def _connect(self) -> imaplib.IMAP4_SSL:
        host, port, username, password, folder = self._login
        imap = imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=30)
        imap.login(username, password)
        status, _ = imap.select(folder)
        if status != "OK":
            imap.logout()
            raise fetch.FetchError("folder not found")
        return imap

    def unseen(self) -> list[tuple[str, bytes]]:
        imap = self._connect()
        try:
            _, found = imap.uid("SEARCH", "UNSEEN")
            messages = []
            for uid in (found[0] or b"").decode().split():
                _, parts = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if isinstance(raw, bytes):
                    messages.append((uid, raw))
            return messages
        finally:
            imap.logout()

    def mark_seen(self, uids: Sequence[str]) -> None:
        if not uids:
            return
        imap = self._connect()
        try:
            imap.uid("STORE", ",".join(uids), "+FLAGS", "(\\Seen)")
        finally:
            imap.logout()


class EmailSource(PollingSource):
    """Polls one mailbox. The first poll takes existing mail as the baseline; later unseen
    messages are parsed, relayed if they pass the sender and DKIM checks, and marked seen once
    handled. Rejected messages are marked seen and counted by reason (never logged by content)."""

    kind: SourceKind = "email"

    def __init__(
        self,
        name: str,
        *,
        host: str,
        username: str,
        password_env: str,
        allowed_senders: Sequence[str],
        trusted_results_host: str,
        port: int = 993,
        folder: str = "INBOX",
        client: MailClient | None = None,
        env: Mapping[str, str] = os.environ,
        **options: Any,
    ) -> None:
        super().__init__(name, **options)
        self._imap = (host, port, username, password_env, folder)
        self._client, self._env = client, env
        self._rules = (tuple(allowed_senders), trusted_results_host)
        self._handled: list[str] = []
        self.rejected: Counter[str] = Counter()

    def _mailbox(self) -> MailClient:
        if self._client is None:
            host, port, username, password_env, folder = self._imap
            password = self._env.get(password_env)
            if not password:
                raise MissingSecretError(password_env)
            return ImapMailbox(host, port, username, password, folder)
        return self._client

    def _unseen(self) -> list[tuple[str, bytes]]:
        try:
            return self._mailbox().unseen()
        except (imaplib.IMAP4.error, OSError) as e:
            raise fetch.FetchError("imap") from e

    async def fetch_items(self) -> list[Item] | None:
        messages = await asyncio.to_thread(self._unseen)
        self.health.checked(self._now())
        allowed, trusted = self._rules
        items, rejected = [], []
        self._handled = []
        for uid, raw in messages:
            try:
                items.append(parse(raw, allowed, trusted))
                self._handled.append(uid)
            except EmailRejected as e:
                if self._baseline.taken:
                    self.rejected[e.kind] += 1
                    log.warning("%s ignored one message: %s", self.name, e.kind)
                rejected.append(uid)
        if rejected:
            await asyncio.to_thread(self._mark, rejected)
        return items

    def _mark(self, uids: Sequence[str]) -> None:
        try:
            self._mailbox().mark_seen(uids)
        except (imaplib.IMAP4.error, OSError) as e:
            raise fetch.FetchError("imap") from e

    async def after_relay(self, items: list[Item]) -> None:
        handled, self._handled = self._handled, []
        if handled:
            await asyncio.to_thread(self._mark, handled)
