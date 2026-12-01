"""Build the alert sources a campus config describes. Drills and replays are added by the caller
(they always exist); configured pollers start only when live feeds are on. Webhook sources are
passive (they only receive signed requests), so they are registered whenever they are enabled
and their secret is set.
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from campus_safety import events
from campus_safety.lake.storage import Lake
from campus_safety.official.alerts import OfficialAlertSource
from campus_safety.official.campus import CampusConfig, SourceConfig
from campus_safety.official.common import Health
from campus_safety.official.email_source import EmailSource
from campus_safety.official.feeds import FeedSource
from campus_safety.official.ipaws import FEED_URL, IpawsSource
from campus_safety.official.rave import RaveFeedSource
from campus_safety.official.vendor import VendorSource
from campus_safety.official.webhook import WebhookSource

log = logging.getLogger(__name__)
Options = Mapping[str, Mapping[str, Any]]  # per source name: extra constructor arguments (tests)


@dataclass
class Entry:
    """One configured source and what became of it: on, off (disabled or live feeds off), or
    missing_secret (its environment variable is not set)."""

    config: SourceConfig
    state: str
    source: Any = None

    @property
    def health(self) -> Health | None:
        found = getattr(self.source, "health", None)
        return found if isinstance(found, Health) else None


@dataclass
class Registry:
    entries: list[Entry] = field(default_factory=list)
    webhooks: dict[str, WebhookSource] = field(default_factory=dict)

    @property
    def running(self) -> list[OfficialAlertSource]:
        return [e.source for e in self.entries if e.state == "on"]

    @property
    def watcher(self) -> RaveFeedSource | None:
        """The first running web page source: what /api/watcher reports."""
        return next((s for s in self.running if isinstance(s, RaveFeedSource)), None)


def _poller(
    config: SourceConfig,
    campus: CampusConfig,
    lake: Lake | None,
    env: Mapping[str, str],
    extra: Mapping[str, Any],
) -> Any:
    p = dict(config.params)
    common: dict[str, Any] = {
        "all_clear_words": config.all_clear_words,
        "category": config.category,
        "test_only": config.test_only,
        **({"interval_seconds": p["interval_seconds"]} if "interval_seconds" in p else {}),
        **extra,
    }
    if config.kind == "web_page":
        return RaveFeedSource(p["campus"], lake, name=config.name, url=p["url"], **common)
    if config.kind == "cap_rss":
        rules = {k: p[k] for k in ("language", "areas", "categories") if k in p}
        return FeedSource(config.name, p["url"], lake=lake, **rules, **common)
    if config.kind == "ipaws":
        codes = {"event_codes": p["event_codes"]} if "event_codes" in p else {}
        return IpawsSource(
            config.name,
            p.get("url", FEED_URL),
            state_fips=p["state_fips"],
            county_codes=p["county_codes"],
            service_area=campus.map.service_area,
            lake=lake,
            **codes,
            **common,
        )
    if config.kind == "email":
        keys = ("host", "username", "password_env", "allowed_senders", "trusted_results_host")
        mailbox = {k: p[k] for k in (*keys, "port", "folder") if k in p}
        return EmailSource(config.name, **mailbox, env=env, **common)
    api = {k: p[k] for k in ("filter", "auth_header", "auth_env") if k in p}
    return VendorSource(
        config.name, p["url"], p["mapping"], timezone=campus.timezone, env=env, **api, **common
    )


def required_envs(config: SourceConfig) -> tuple[str, ...]:
    """Secrets a source cannot start without (a webhook's rotation secret is optional)."""
    if config.kind == "webhook":
        return (str(config.params["secret_env"]),)
    return config.secret_envs()


def build(
    campus: CampusConfig,
    *,
    live: bool,
    lake: Lake | None = None,
    env: Mapping[str, str] = os.environ,
    options: Options | None = None,
    calendar: events.Calendar | None = None,
) -> Registry:
    registry = Registry()
    for config in campus.alert_sources:
        extra = (options or {}).get(config.name, {})
        missing = [name for name in required_envs(config) if not env.get(name)]
        if not config.enabled or (config.kind != "webhook" and not live):
            registry.entries.append(Entry(config, "off"))
        elif missing:
            log.warning("%s not started: secret %s is not set", config.name, missing[0])
            registry.entries.append(Entry(config, "missing_secret"))
        elif config.kind == "webhook":
            secrets = [env.get(name, "") for name in config.secret_envs()]
            hook = WebhookSource(
                config.name,
                [s for s in secrets if s],
                test_only=config.test_only,
                all_clear_words=config.all_clear_words,
                category=config.category,  # type: ignore[arg-type]  # checked by the loader
                **extra,
            )
            registry.webhooks[config.name] = hook
            registry.entries.append(Entry(config, "on", hook))
        else:
            timing = {"calendar": calendar, **extra} if calendar is not None else extra
            source = _poller(config, campus, lake, env, timing)
            registry.entries.append(Entry(config, "on", source))
    return registry
