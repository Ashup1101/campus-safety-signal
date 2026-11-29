"""Vendor alert APIs (`vendor_api`): any JSON endpoint that lists alerts, read through a field
mapping in the campus config. This is a mapping pattern, not a claim of compatibility with any
particular vendor's API: a university supplies its endpoint, credential and paths.

Paths are dotted ("data.items", "message.body"; a number indexes a list). An item missing a mapped
field is skipped and health records the error kind "mapping". The credential header value comes
from an environment variable, is sent only to the configured URL (no redirects) and never logged.
"""

import asyncio
import json
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, tzinfo
from typing import Any

from campus_safety import fetch
from campus_safety.official.alerts import SourceKind
from campus_safety.official.common import Item, LayoutError, MissingSecretError, PollingSource

VENDOR_STATUS = "Alert"
_MISSING = object()

Get = Callable[..., fetch.Page]


def at_path(data: object, path: str) -> object:
    """The value at a dotted path, or _MISSING."""
    found: object = data
    for part in path.split(".") if path else ():
        if isinstance(found, dict) and part in found:
            found = found[part]
        elif isinstance(found, list) and part.isdigit() and int(part) < len(found):
            found = found[int(part)]
        else:
            return _MISSING
    return found


def _time(value: object, form: str, zone: tzinfo) -> datetime | None:
    try:
        if form in ("epoch", "epoch_ms") and isinstance(value, int | float):
            seconds = value / 1000 if form == "epoch_ms" else value
            return datetime.fromtimestamp(seconds, UTC)
        if not isinstance(value, str):
            return None
        when = datetime.fromisoformat(value) if form == "iso" else datetime.strptime(value, form)
    except (ValueError, OverflowError, OSError):
        return None
    return when if when.tzinfo else when.replace(tzinfo=zone)  # naive: the campus's own time


def parse(
    data: object, mapping: Mapping[str, str], wanted: Mapping[str, object] | None, zone: tzinfo
) -> tuple[list[Item], int]:
    """(items, skipped): every listed alert the mapping can read, in API order."""
    listed = at_path(data, mapping.get("items", ""))
    if not isinstance(listed, list):
        raise LayoutError("items path is not a list")
    items, skipped = [], 0
    form = mapping.get("sent_at_format", "iso")
    for entry in listed:
        if wanted is not None and at_path(entry, str(wanted["field"])) != wanted["value"]:
            continue
        found_id, text = at_path(entry, mapping["id"]), at_path(entry, mapping["text"])
        sent = _time(at_path(entry, mapping["sent_at"]), form, zone)
        status = at_path(entry, mapping["status"]) if "status" in mapping else VENDOR_STATUS
        if (
            not isinstance(found_id, str | int)
            or isinstance(found_id, bool)
            or not isinstance(text, str)
            or not text.strip()
            or sent is None
            or not isinstance(status, str)
        ):
            skipped += 1
            continue
        items.append(Item(str(found_id), text.strip(), sent, status))
    return items, skipped


class VendorSource(PollingSource):
    kind: SourceKind = "vendor_api"

    def __init__(
        self,
        name: str,
        url: str,
        mapping: Mapping[str, str],
        *,
        filter: Mapping[str, object] | None = None,  # the config's own word
        auth_header: str | None = None,
        auth_env: str | None = None,
        timezone: tzinfo = UTC,
        get: Get | None = None,
        env: Mapping[str, str] = os.environ,
        **options: Any,
    ) -> None:
        super().__init__(name, **options)
        self.url, self._mapping, self._filter = url, dict(mapping), filter
        self._auth = (auth_header, auth_env)
        self._zone, self._get, self._env = timezone, get, env
        self._etag: str | None = None
        self._last_modified: str | None = None

    def _headers(self) -> dict[str, str] | None:
        header, variable = self._auth
        if not header or not variable:
            return None
        value = self._env.get(variable)
        if not value:
            raise MissingSecretError(variable)
        return {header: value}

    async def fetch_items(self) -> list[Item] | None:
        get = self._get or fetch.polite_get
        page = await asyncio.to_thread(
            get,
            self.url,
            etag=self._etag,
            last_modified=self._last_modified,
            headers=self._headers(),
        )
        self._etag, self._last_modified = page.etag, page.last_modified
        self.health.checked(self._now(), page.status)
        if page.status == 304:
            return None
        try:
            data = json.loads(page.body)
        except ValueError as e:
            raise LayoutError("not JSON") from e
        items, skipped = parse(data, self._mapping, self._filter, self._zone)
        if skipped:
            self.health.last_error = "mapping"
        return items
