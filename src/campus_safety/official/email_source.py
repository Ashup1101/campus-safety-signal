"""Official alert emails (`email`): a mailbox subscribed directly to the campus alert list.

A message is an alert only if its single From address is on the source's allowlist AND the
receiving server's own Authentication-Results header (the first one whose authserv-id is the
trusted host from config) shows dkim=pass for the sender's domain. Headers added further down
the chain are ignored: anyone can write them. Text is the text/plain part verbatim (else HTML
reduced to text); id is the Message-ID; time is the Date header.
"""

import email
import email.policy
import re
from collections.abc import Sequence
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime

from campus_safety.official.common import Item, html_to_text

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
