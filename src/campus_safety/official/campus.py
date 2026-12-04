"""The campus config (configs/campus.yaml): one file describes a campus and its official alert
sources, so a new university is a config file plus its own secrets, not new code.

Validated at load; an invalid file stops start-up with an error naming the field. Secrets appear
only as environment-variable names (`*_env`); errors never echo a configured value.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast, get_args
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from campus_safety import events
from campus_safety.official.look import (
    BusyArea,
    LookError,
    MapArea,
    Theme,
    parse_busy_areas,
    parse_map,
    parse_theme,
)
from campus_safety.official.weather import REFUSED_CODES

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "configs" / "campus.yaml"
EVENTS = ROOT / "configs" / "events.yaml"
MAX_RESOURCES, MAX_LABEL, MAX_CONTACTS = 8, 60, 6
# Help links when a campus lists none: IU's own pages (today's app links).
IU_RESOURCES = (
    (
        "IU Notify alerts and the Guardian app",
        "https://protect.iu.edu/emergency-continuity/emergency-alerts/guardian-app.html",
    ),
    (
        "IU Bloomington emergency contacts and night escort",
        "https://protect.iu.edu/emergency-continuity/emergency-contacts/iub.html",
    ),
    ("IU's live alert page", "https://emergency.iu.edu/rave/index.html"),
)
ConfiguredKind = Literal["web_page", "cap_rss", "email", "webhook", "vendor_api", "ipaws"]
MIN_INTERVAL_SECONDS = 30.0
DEFAULT_ALL_CLEAR: dict[str, tuple[str, ...]] = {
    "web_page": ("Normal",),
    "cap_rss": ("Cancel",),
    "ipaws": ("Cancel",),
}
DEFAULT_CATEGORY = {"ipaws": "weather"}
MAPPING_FIELDS = ("items", "id", "text", "sent_at", "sent_at_format", "status")
MAPPING_REQUIRED = ("id", "text", "sent_at")
_ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_TOP = {
    "id",
    "name",
    "short_name",
    "institution",
    "console_title",
    "timezone",
    "theme",
    "map",
    "event_nights",
    "resources",
    "contacts",
    "alert_sources",
    "busy_areas",
    "crowd_reports",
}
_SOURCE = {"name", "kind", "enabled", "test_only", "all_clear_words", "category", "params"}
CATEGORIES = ("emergency", "weather")
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


class CampusConfigError(ValueError):
    """The campus config is unusable; the message names the field (never a configured value)."""


Check = Callable[[str, object], object]


def _text(field: str, value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CampusConfigError(f"{field}: must be non-empty text")
    return value


def _url(field: str, value: object) -> str:
    if not isinstance(value, str) or not re.match(r"^https?://[^\s/]+", value):
        raise CampusConfigError(f"{field}: must be an http(s) URL")
    return value


def _interval(field: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise CampusConfigError(f"{field}: must be a number of seconds")
    if value < MIN_INTERVAL_SECONDS:
        raise CampusConfigError(f"{field}: interval must be at least {MIN_INTERVAL_SECONDS:.0f} s")
    return float(value)


def _port(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 < value < 65536:
        raise CampusConfigError(f"{field}: must be a port number")
    return value


def _texts(field: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise CampusConfigError(f"{field}: must be a non-empty list of text")
    return tuple(_text(f"{field}[{i}]", item) for i, item in enumerate(value))


def _env(field: str, value: object) -> str:
    if not isinstance(value, str) or not _ENV_NAME.match(value):
        raise CampusConfigError(
            f"{field}: secret must be an environment variable name (like CAMPUS_HOOK_SECRET),"
            " never the value"
        )
    return value


def _mapping(field: str, value: object) -> dict[str, str]:
    if not isinstance(value, dict):
        raise CampusConfigError(f"{field}: must be a mapping of dotted paths")
    for key in value:
        if key not in MAPPING_FIELDS:
            raise CampusConfigError(f"{field}.{key}: unknown mapping field")
    for key in MAPPING_REQUIRED:
        if key not in value:
            raise CampusConfigError(f"{field}.{key}: required")
    return {key: _text(f"{field}.{key}", path) for key, path in value.items()}


def _filter(field: str, value: object) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != {"field", "value"}:
        raise CampusConfigError(f"{field}: must have exactly 'field' and 'value'")
    if not isinstance(value["value"], str | int | float | bool):
        raise CampusConfigError(f"{field}.value: must be text, a number or true/false")
    return {"field": _text(f"{field}.field", value["field"]), "value": value["value"]}


def _state_fips(field: str, value: object) -> tuple[str, ...]:
    codes = _texts(field, value)
    for i, code in enumerate(codes):
        if not re.fullmatch(r"\d{2}", code):
            raise CampusConfigError(f"{field}[{i}]: a 2-digit state FIPS code in quotes, like '18'")
    return codes


def _county_codes(field: str, value: object) -> tuple[str, ...]:
    codes = _texts(field, value)
    for i, code in enumerate(codes):
        if not re.fullmatch(r"\d{6}", code):
            raise CampusConfigError(f"{field}[{i}]: a 6-digit SAME code in quotes, like '018105'")
    return codes


def _event_codes(field: str, value: object) -> tuple[str, ...]:
    codes = tuple(c.upper() for c in _texts(field, value))
    for i, code in enumerate(codes):
        if not re.fullmatch(r"[A-Z]{3}", code):
            raise CampusConfigError(f"{field}[{i}]: a 3-letter SAME event code, like TOR")
        if code in REFUSED_CODES:
            raise CampusConfigError(f"{field}[{i}]: {code} describes people and is never relayed")
    return codes


# kind: ((required params), (optional params)), each (name, check)
_PARAMS: dict[str, tuple[tuple[tuple[str, Check], ...], tuple[tuple[str, Check], ...]]] = {
    "web_page": ((("url", _url), ("campus", _text)), (("interval_seconds", _interval),)),
    "cap_rss": (
        (("url", _url),),
        (
            ("interval_seconds", _interval),
            ("language", _text),
            ("areas", _texts),
            ("categories", _texts),
        ),
    ),
    "webhook": ((("secret_env", _env),), (("old_secret_env", _env),)),
    "email": (
        (
            ("host", _text),
            ("username", _text),
            ("password_env", _env),
            ("allowed_senders", _texts),
            ("trusted_results_host", _text),
        ),
        (("port", _port), ("folder", _text), ("interval_seconds", _interval)),
    ),
    "ipaws": (
        (("state_fips", _state_fips), ("county_codes", _county_codes)),
        (("url", _url), ("event_codes", _event_codes), ("interval_seconds", _interval)),
    ),
    "vendor_api": (
        (("url", _url), ("mapping", _mapping)),
        (
            ("auth_header", _text),
            ("auth_env", _env),
            ("interval_seconds", _interval),
            ("filter", _filter),
        ),
    ),
}


@dataclass(frozen=True)
class SourceConfig:
    name: str
    kind: ConfiguredKind
    enabled: bool
    test_only: bool
    all_clear_words: tuple[str, ...]
    params: Mapping[str, Any]
    category: str = "emergency"  # "weather" for a weather feed (people can mute it separately)

    def secret_envs(self) -> tuple[str, ...]:
        """Environment-variable names this source reads its secrets from, in config order."""
        return tuple(str(v) for k, v in self.params.items() if k.endswith("_env"))

    def interval(self, default: float = 60.0) -> float:
        return float(self.params.get("interval_seconds", default))


@dataclass(frozen=True)
class CampusConfig:
    id: str
    name: str
    short_name: str
    timezone: ZoneInfo
    alert_sources: tuple[SourceConfig, ...]
    institution: str = ""  # whose service this is not ("Not an official IU service")
    console_title: str = ""  # the police console's heading
    theme: Theme = field(default_factory=Theme)
    map: MapArea = field(default_factory=MapArea)
    event_nights: Path = EVENTS  # this campus's event-night calendar (configs/events.yaml format)
    resources: tuple[tuple[str, str], ...] = IU_RESOURCES  # help links: (label, https URL)
    contacts: tuple[
        tuple[str, str, str], ...
    ] = ()  # (label, phone, public source URL); 911 is added by the apps
    busy_areas: tuple[BusyArea, ...] = ()  # Busy now places: areas and venues, never businesses
    crowd_reports: bool = True  # "Crowded here" reports (v26); false keeps them off for good

    def public(self) -> dict[str, object]:
        """What the apps may show (public, before sign-in): names, look, map area and help links.
        Never source details, secrets or their variable names."""
        return {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "timezone": self.timezone.key,
            "institution": self.institution or self.short_name,
            "console_title": self.console_title or f"{self.short_name} demo console",
            "theme": self.theme.public(),
            "map": self.map.public(),
            "resources": [{"label": label, "url": url} for label, url in self.resources],
            "contacts": [
                {"label": label, "tel": tel, "source": source}
                for label, tel, source in self.contacts
            ],
        }

    def source(self, name: str) -> SourceConfig | None:
        return next((s for s in self.alert_sources if s.name == name), None)


def _unknown(field: str, found: Mapping[str, object], allowed: set[str]) -> None:
    for key in found:
        if key not in allowed:
            raise CampusConfigError(f"{field}{key}: unknown field")


def _params(field: str, kind: str, raw: object) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise CampusConfigError(f"{field}: must be a mapping")
    required, optional = _PARAMS[kind]
    checks = dict(required + optional)
    for key in raw:
        if key not in checks:
            if f"{key}_env" in checks:
                raise CampusConfigError(
                    f"{field}.{key}: secrets are never written here; set {key}_env to the name"
                    " of an environment variable instead"
                )
            raise CampusConfigError(f"{field}.{key}: unknown param for kind {kind}")
    for key, _ in required:
        if key not in raw:
            raise CampusConfigError(f"{field}.{key}: required for kind {kind}")
    if ("auth_header" in raw) != ("auth_env" in raw):
        raise CampusConfigError(f"{field}.auth_env: auth_header and auth_env go together")
    return {key: checks[key](f"{field}.{key}", raw[key]) for key in checks if key in raw}


def _flag(field: str, value: object, default: bool) -> bool:
    if value is None:
        return default
    if not isinstance(value, bool):
        raise CampusConfigError(f"{field}: must be true or false")
    return value


def _source(index: int, raw: object, seen: set[str]) -> SourceConfig:
    at = f"alert_sources[{index}]"
    if not isinstance(raw, dict):
        raise CampusConfigError(f"{at}: must be a mapping")
    _unknown(f"{at}.", raw, _SOURCE)
    name = raw.get("name")
    if not isinstance(name, str) or not _NAME.match(name):
        raise CampusConfigError(f"{at}.name: lower-case letters, digits and _ only")
    if name in seen:
        raise CampusConfigError(f"{at}.name: duplicate source name")
    seen.add(name)
    kind = raw.get("kind")
    if not isinstance(kind, str) or kind not in get_args(ConfiguredKind):
        raise CampusConfigError(
            f"{at}.kind: must be one of {', '.join(get_args(ConfiguredKind))}"
            " (drills and replays are built in)"
        )
    words = raw.get("all_clear_words")
    clear = DEFAULT_ALL_CLEAR.get(kind, ()) if words is None else _all_clear(at, words)
    return SourceConfig(
        name=name,
        kind=cast(ConfiguredKind, kind),
        enabled=_flag(f"{at}.enabled", raw.get("enabled"), True),
        test_only=_flag(f"{at}.test_only", raw.get("test_only"), False),
        all_clear_words=clear,
        category=_category(at, raw.get("category"), DEFAULT_CATEGORY.get(kind, "emergency")),
        params=_params(f"{at}.params", kind, raw.get("params")),
    )


def _category(at: str, value: object, default: str = "emergency") -> str:
    if value is None:
        return default
    if value not in CATEGORIES:
        raise CampusConfigError(f"{at}.category: must be one of {', '.join(CATEGORIES)}")
    return str(value)


def _all_clear(at: str, words: object) -> tuple[str, ...]:
    if not isinstance(words, list):
        raise CampusConfigError(f"{at}.all_clear_words: must be a list of words")
    return tuple(_text(f"{at}.all_clear_words[{i}]", w) for i, w in enumerate(words))


def _event_nights(raw: object, base: Path) -> Path:
    if raw is None:
        return EVENTS
    path = Path(_text("event_nights", raw))
    path = path if path.is_absolute() else base / path
    if not path.is_file():
        raise CampusConfigError("event_nights: file not found")
    try:
        events.load(path)
    except (ValueError, KeyError, TypeError, yaml.YAMLError) as e:
        raise CampusConfigError("event_nights: not a valid events file") from e
    return path


def _resources(raw: object) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return IU_RESOURCES
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_RESOURCES:
        raise CampusConfigError(f"resources: must list 1 to {MAX_RESOURCES} help links")
    found = []
    for i, entry in enumerate(raw):
        at = f"resources[{i}]"
        if not isinstance(entry, dict) or set(entry) != {"label", "url"}:
            raise CampusConfigError(f"{at}: must have exactly label and url")
        label = _text(f"{at}.label", entry["label"])
        if len(label) > MAX_LABEL:
            raise CampusConfigError(f"{at}.label: at most {MAX_LABEL} characters")
        url = entry["url"]
        if not isinstance(url, str) or not re.match(r"^https://[^\s/]+\.[^\s/]+(/\S*)?$", url):
            raise CampusConfigError(f"{at}.url: must be an https link")
        found.append((label, url))
    return tuple(found)


def _contacts(raw: object) -> tuple[tuple[str, str, str], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CONTACTS:
        raise CampusConfigError(f"contacts: must list 1 to {MAX_CONTACTS} phone numbers")
    found = []
    for i, entry in enumerate(raw):
        at = f"contacts[{i}]"
        if not isinstance(entry, dict) or set(entry) != {"label", "tel", "source"}:
            raise CampusConfigError(f"{at}: must have exactly label, tel and source")
        label = _text(f"{at}.label", entry["label"])
        if len(label) > MAX_LABEL:
            raise CampusConfigError(f"{at}.label: at most {MAX_LABEL} characters")
        tel = entry["tel"]
        if not isinstance(tel, str) or not re.match(r"^\+?[0-9][0-9 ()-]{2,19}$", tel):
            raise CampusConfigError(f"{at}.tel: digits, spaces, dashes and + only")
        source = entry["source"]
        if not isinstance(source, str) or not re.match(
            r"^https://[^\s/]+\.[^\s/]+(/\S*)?$", source
        ):
            raise CampusConfigError(f"{at}.source: the public https page the number comes from")
        found.append((label, tel, source))
    return tuple(found)


def parse(data: object, base: Path = ROOT) -> CampusConfig:
    if not isinstance(data, dict):
        raise CampusConfigError("campus config: must be a mapping")
    _unknown("", data, _TOP)
    for key in ("id", "name", "short_name", "timezone"):
        if key not in data:
            raise CampusConfigError(f"{key}: required")
    try:
        zone = ZoneInfo(_text("timezone", data["timezone"]))
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise CampusConfigError("timezone: unknown time zone") from e
    raw_sources = data.get("alert_sources") or []
    if not isinstance(raw_sources, list):
        raise CampusConfigError("alert_sources: must be a list")
    seen: set[str] = set()
    try:
        theme, area = parse_theme(data.get("theme")), parse_map(data.get("map"))
        busy_areas = parse_busy_areas(data.get("busy_areas"), area)
    except LookError as e:
        raise CampusConfigError(str(e)) from e
    return CampusConfig(
        id=_text("id", data["id"]),
        name=_text("name", data["name"]),
        short_name=_text("short_name", data["short_name"]),
        timezone=zone,
        alert_sources=tuple(_source(i, raw, seen) for i, raw in enumerate(raw_sources)),
        institution=_text("institution", data["institution"]) if "institution" in data else "",
        console_title=(
            _text("console_title", data["console_title"]) if "console_title" in data else ""
        ),
        theme=theme,
        map=area,
        event_nights=_event_nights(data.get("event_nights"), base),
        resources=_resources(data.get("resources")),
        contacts=_contacts(data.get("contacts")),
        busy_areas=busy_areas,
        crowd_reports=_flag("crowd_reports", data.get("crowd_reports"), True),
    )


def load(path: Path = CONFIG) -> CampusConfig:
    if not path.exists():
        raise CampusConfigError(f"campus config not found: {path}")
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise CampusConfigError(f"campus config is not valid YAML: {path}") from e
    return parse(data)
