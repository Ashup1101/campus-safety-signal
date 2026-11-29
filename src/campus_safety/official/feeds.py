"""Alert feeds (`cap_rss`): RSS 2.0, Atom, or a bare CAP 1.2 document, read with defusedxml.

Items come out in feed order. An entry that carries a CAP alert is read as CAP (status, msgType,
language and area rules apply); otherwise text is the description / summary with HTML reduced to
plain text, time is pubDate / updated and the id is guid / id. A feed whose items lack an id, time
or text is a layout error: never a partial guess.
"""

from collections.abc import Sequence
from datetime import datetime
from email.utils import parsedate_to_datetime
from xml.etree.ElementTree import Element

from campus_safety.official import cap
from campus_safety.official.common import Item, LayoutError, html_to_text

ATOM = "{http://www.w3.org/2005/Atom}"
FEED_STATUS = "Alert"  # RSS and Atom carry no status word of their own


def _child(element: Element, tag: str) -> str:
    found = element.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _embedded_cap(element: Element) -> Element | None:
    return next((e for e in element.iter() if e is not element and cap.is_cap(e)), None)


def _aware(value: datetime | None) -> datetime:
    if value is None or value.tzinfo is None:
        raise LayoutError("item time has no offset")
    return value


def _rss_time(value: str) -> datetime:
    try:
        return _aware(parsedate_to_datetime(value))
    except (TypeError, ValueError, IndexError) as e:
        raise LayoutError("unreadable pubDate") from e


def _atom_time(value: str) -> datetime:
    try:
        return _aware(datetime.fromisoformat(value))
    except ValueError as e:
        raise LayoutError("unreadable updated time") from e


def _wanted(found: Sequence[str], categories: Sequence[str]) -> bool:
    if not categories:
        return True
    wanted = {c.lower() for c in categories}
    return any(c.lower() in wanted for c in found)


def _rss(
    channel: Element, categories: Sequence[str], language: str | None, areas: Sequence[str]
) -> list[Item | None]:
    items: list[Item | None] = []
    for index, item in enumerate(channel.findall("item")):
        if not _wanted([c.text or "" for c in item.findall("category")], categories):
            continue
        embedded = _embedded_cap(item)
        if embedded is not None:
            items.append(cap.parse_element(embedded, language, areas))
            continue
        guid, when = _child(item, "guid") or _child(item, "link"), _child(item, "pubDate")
        text = html_to_text(_child(item, "description")) or _child(item, "title")
        if not (guid and when and text):
            raise LayoutError(f"item {index}: missing guid, pubDate or description")
        link = _child(item, "link") or None
        items.append(Item(guid, text, _rss_time(when), FEED_STATUS, link=link))
    return items


def _atom_text(entry: Element) -> str:
    for tag in ("summary", "content"):
        found = entry.find(f"{ATOM}{tag}")
        if found is not None and (found.text or "").strip():
            raw = found.text or ""
            return html_to_text(raw) if found.get("type") in ("html", "xhtml") else raw.strip()
    return _child(entry, f"{ATOM}title")


def _atom(
    feed: Element, categories: Sequence[str], language: str | None, areas: Sequence[str]
) -> list[Item | None]:
    items: list[Item | None] = []
    for index, entry in enumerate(feed.findall(f"{ATOM}entry")):
        terms = [c.get("term") or c.get("label") or "" for c in entry.findall(f"{ATOM}category")]
        if not _wanted(terms, categories):
            continue
        embedded = _embedded_cap(entry)
        if embedded is not None:
            items.append(cap.parse_element(embedded, language, areas))
            continue
        entry_id = _child(entry, f"{ATOM}id")
        when = _child(entry, f"{ATOM}updated") or _child(entry, f"{ATOM}published")
        text = _atom_text(entry)
        if not (entry_id and when and text):
            raise LayoutError(f"entry {index}: missing id, updated or summary")
        link = entry.find(f"{ATOM}link")
        href = link.get("href") if link is not None else None
        items.append(Item(entry_id, text, _atom_time(when), FEED_STATUS, link=href))
    return items


def parse(
    data: bytes | str,
    language: str | None = None,
    areas: Sequence[str] = (),
    categories: Sequence[str] = (),
) -> list[Item]:
    """Every relayable item in feed order (skipped CAP messages left out)."""
    root = cap.safe_xml(data)
    if cap.is_cap(root):
        found: list[Item | None] = [cap.parse_element(root, language, areas)]
    elif root.tag == "rss" and (channel := root.find("channel")) is not None:
        found = _rss(channel, categories, language, areas)
    elif root.tag == f"{ATOM}feed":
        found = _atom(root, categories, language, areas)
    else:
        raise LayoutError("not an RSS, Atom or CAP document")
    return [item for item in found if item is not None]
