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

from campus_safety.official.look import LookError, MapArea, Theme, parse_map, parse_theme

CONFIG = Path(__file__).resolve().parents[3] / "configs" / "campus.yaml"
ConfiguredKind = Literal["web_page", "cap_rss", "email", "webhook", "vendor_api"]
MIN_INTERVAL_SECONDS = 30.0
DEFAULT_ALL_CLEAR: dict[str, tuple[str, ...]] = {"web_page": ("Normal",), "cap_rss": ("Cancel",)}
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
    "alert_sources",
}
_SOURCE = {"name", "kind", "enabled", "test_only", "all_clear_words", "params"}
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

    def public(self) -> dict[str, str]:
        """What the apps may show: names only."""
        return {
            "id": self.id,
            "name": self.name,
            "short_name": self.short_name,
            "institution": self.institution or self.short_name,
            "console_title": self.console_title or f"{self.short_name} demo console",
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
        params=_params(f"{at}.params", kind, raw.get("params")),
    )


def _all_clear(at: str, words: object) -> tuple[str, ...]:
    if not isinstance(words, list):
        raise CampusConfigError(f"{at}.all_clear_words: must be a list of words")
    return tuple(_text(f"{at}.all_clear_words[{i}]", w) for i, w in enumerate(words))


def parse(data: object) -> CampusConfig:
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
    )


def load(path: Path = CONFIG) -> CampusConfig:
    if not path.exists():
        raise CampusConfigError(f"campus config not found: {path}")
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise CampusConfigError(f"campus config is not valid YAML: {path}") from e
    return parse(data)
