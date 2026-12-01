"""CAP 1.2 (Common Alerting Protocol) alerts, the OASIS standard many campus and public warning
systems publish.

Parsed with defusedxml only: a DTD, entity or external reference is refused outright. status
Actual is an official alert, Exercise reaches test accounts only, and Test / System / Draft are
skipped. msgType Cancel carries the status word "Cancel" (the CAP all-clear); Alert and Update
relay. Text is info/description, then a blank line and info/instruction when present, from the
first info block in the configured language (default: the first one).

Weather fields (v22): expires, the identifiers in references, event, the SAME eventCode,
senderName, headline, area polygons as (lat, lon) rings and SAME geocodes. An unreadable expires
or polygon is a layout error, never a guess.
"""

import re
from collections.abc import Sequence
from datetime import datetime
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from campus_safety.official.common import Item, LayoutError

NAMESPACES = ("urn:oasis:names:tc:emergency:cap:1.2", "urn:oasis:names:tc:emergency:cap:1.1")
OFFICIAL, EXERCISE = "Actual", "Exercise"
SKIPPED_STATUS = {"Test", "System", "Draft"}
RELAYED_TYPES = {"Alert", "Update"}
CANCEL = "Cancel"


class UnsafeXmlError(LayoutError):
    """The XML declares a DTD or entities; never parsed."""


def safe_xml(data: bytes | str) -> Element:
    try:
        return fromstring(data, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as e:
        raise UnsafeXmlError(type(e).__name__) from e
    except ParseError as e:
        raise LayoutError("not well-formed XML") from e


def is_cap(element: Element) -> bool:
    return any(element.tag == f"{{{ns}}}alert" for ns in NAMESPACES)


def _ns(element: Element) -> str:
    return element.tag[1 : element.tag.index("}")]


def _text(element: Element, path: str, ns: str) -> str:
    found = element.find(re.sub(r"(\w+)", rf"{{{ns}}}\1", path))
    return (found.text or "").strip() if found is not None else ""


def _sent(value: str, field: str = "sent") -> datetime:
    try:
        sent = datetime.fromisoformat(value)
    except ValueError as e:
        raise LayoutError(f"unreadable {field} time") from e
    if sent.tzinfo is None:
        raise LayoutError(f"{field} time has no offset")
    return sent


def _references(value: str) -> tuple[str, ...]:
    """CAP references are space-separated sender,identifier,sent triples; the identifiers."""
    found = []
    for triple in value.split():
        parts = triple.split(",")
        if len(parts) != 3 or not parts[1]:
            raise LayoutError("unreadable references")
        found.append(parts[1])
    return tuple(found)


def _same_code(info: Element, ns: str) -> str | None:
    for code in info.findall(f"{{{ns}}}eventCode"):
        if _text(code, "valueName", ns).upper() == "SAME":
            return _text(code, "value", ns).upper() or None
    return None


def _geocodes(info: Element, ns: str) -> tuple[str, ...]:
    return tuple(
        _text(code, "value", ns)
        for code in info.iter(f"{{{ns}}}geocode")
        if _text(code, "valueName", ns).upper() == "SAME" and _text(code, "value", ns)
    )


def _polygons(info: Element, ns: str) -> tuple[tuple[tuple[float, float], ...], ...]:
    rings = []
    for polygon in info.iter(f"{{{ns}}}polygon"):
        try:
            ring = tuple(
                (float(lat), float(lon))
                for lat, lon in (pair.split(",") for pair in (polygon.text or "").split())
            )
        except ValueError as e:
            raise LayoutError("unreadable polygon") from e
        if len(ring) < 4 or ring[0] != ring[-1]:
            raise LayoutError("unreadable polygon")
        rings.append(ring)
    return tuple(rings)


def _language_matches(info: Element, ns: str, language: str | None) -> bool:
    if language is None:
        return True
    found = (_text(info, "language", ns) or "en-US").lower()
    wanted = language.lower()
    return found == wanted or found.startswith(f"{wanted}-")


def _area_matches(info: Element, ns: str, areas: Sequence[str]) -> bool:
    if not areas:
        return True
    wanted = [a.lower() for a in areas]
    for area in info.findall(f"{{{ns}}}area"):
        desc = _text(area, "areaDesc", ns).lower()
        codes = {(code.text or "").strip() for code in area.iter(f"{{{ns}}}value")}
        if any(w in desc for w in wanted) or codes & set(areas):
            return True
    return False


def parse_element(
    alert: Element, language: str | None = None, areas: Sequence[str] = ()
) -> Item | None:
    """One CAP <alert> element as an Item; None when it is skipped (test status, no matching
    language or area, acknowledgement)."""
    if not is_cap(alert):
        raise LayoutError("not a CAP alert")
    ns = _ns(alert)
    identifier, status = _text(alert, "identifier", ns), _text(alert, "status", ns)
    msg_type = _text(alert, "msgType", ns)
    if not identifier:
        raise LayoutError("missing identifier")
    if status in SKIPPED_STATUS:
        return None
    if status not in (OFFICIAL, EXERCISE):
        raise LayoutError("unknown status")
    if msg_type not in RELAYED_TYPES | {CANCEL}:
        return None  # Ack and Error carry no alert
    sent = _sent(_text(alert, "sent", ns))
    info = next(
        (i for i in alert.findall(f"{{{ns}}}info") if _language_matches(i, ns, language)), None
    )
    if info is None or not _area_matches(info, ns, areas):
        return None
    description, instruction = _text(info, "description", ns), _text(info, "instruction", ns)
    text = "\n\n".join(part for part in (description, instruction) if part)
    text = text or _text(info, "headline", ns)
    if not text:
        raise LayoutError("no alert text")
    word = CANCEL if msg_type == CANCEL else (_text(info, "severity", ns) or msg_type)
    expires = _text(info, "expires", ns)
    return Item(
        external_id=identifier,
        text=text,
        sent_at=sent,
        status=word,
        exercise=status == EXERCISE,
        link=_text(info, "web", ns) or None,
        expires=_sent(expires, "expires") if expires else None,
        references=_references(_text(alert, "references", ns)),
        event=_text(info, "event", ns) or None,
        event_code=_same_code(info, ns),
        sender_name=_text(info, "senderName", ns) or None,
        headline=_text(info, "headline", ns) or None,
        polygons=_polygons(info, ns),
        geocodes=_geocodes(info, ns),
    )


def parse(data: bytes | str, language: str | None = None, areas: Sequence[str] = ()) -> Item | None:
    return parse_element(safe_xml(data), language, areas)
