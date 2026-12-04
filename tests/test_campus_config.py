"""The campus config: one file describes a campus and its official alert sources."""

from pathlib import Path
from typing import Any

import pytest
import yaml

from campus_safety.official import campus
from campus_safety.official import rave as rave_module

VALID: dict[str, Any] = {
    "id": "esu",
    "name": "Example State University",
    "short_name": "ESU",
    "timezone": "America/Chicago",
    "alert_sources": [
        {
            "name": "esu_feed",
            "kind": "cap_rss",
            "params": {"url": "https://alerts.example.edu/cap.xml", "interval_seconds": 45},
        },
        {
            "name": "esu_hook",
            "kind": "webhook",
            "test_only": True,
            "all_clear_words": ["All Clear"],
            "params": {"secret_env": "ESU_HOOK_SECRET", "old_secret_env": "ESU_HOOK_OLD"},
        },
    ],
}


def write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "campus.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def with_source(**changes: Any) -> dict[str, Any]:
    source = {**VALID["alert_sources"][0], **changes}
    return {**VALID, "alert_sources": [source]}


def test_valid_config_loads_typed(tmp_path: Path) -> None:
    config = campus.load(write(tmp_path, VALID))
    assert (config.id, config.name, config.short_name) == ("esu", "Example State University", "ESU")
    assert str(config.timezone) == "America/Chicago"
    feed, hook = config.alert_sources
    assert (feed.name, feed.kind, feed.enabled) == ("esu_feed", "cap_rss", True)
    assert not feed.test_only
    assert feed.all_clear_words == ("Cancel",)  # per-kind default
    assert feed.params["interval_seconds"] == 45
    assert hook.test_only and hook.all_clear_words == ("All Clear",)
    assert hook.secret_envs() == ("ESU_HOOK_SECRET", "ESU_HOOK_OLD")
    assert config.source("esu_hook") is hook and config.source("nope") is None


def test_iu_config_describes_rave() -> None:
    config = campus.load()
    assert config.short_name == "IU Bloomington"
    rave, weather = config.alert_sources
    assert (rave.name, rave.kind, rave.enabled) == ("iu_rave_feed", "web_page", True)
    assert rave.params == {"url": rave_module.URL, "campus": "IU Bloomington"}
    assert rave.all_clear_words == ("Normal",)
    assert (weather.name, weather.kind, weather.category) == ("fema_ipaws", "ipaws", "weather")
    assert weather.params == {
        "state_fips": ("18",),
        "county_codes": ("018105",),
        "interval_seconds": 60.0,
    }
    assert weather.all_clear_words == ("Cancel",)


IPAWS_PARAMS: dict[str, Any] = {"state_fips": ["18"], "county_codes": ["018105"]}
IPAWS: dict[str, Any] = {"name": "wx", "kind": "ipaws", "params": IPAWS_PARAMS}


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"state_fips": ["18"]}, "params.county_codes: required"),
        ({"county_codes": ["018105"]}, "params.state_fips: required"),
        ({"state_fips": [18], "county_codes": ["018105"]}, r"params.state_fips\[0\]"),
        ({"state_fips": ["18"], "county_codes": ["18105"]}, r"params.county_codes\[0\]"),
        ({**IPAWS_PARAMS, "event_codes": ["TOR", "CAE"]}, r"event_codes\[1\]: CAE describes"),
        ({**IPAWS_PARAMS, "event_codes": ["tornado"]}, r"event_codes\[0\]"),
        ({**IPAWS_PARAMS, "areas": ["Monroe"]}, "params.areas: unknown param"),
        ({**IPAWS_PARAMS, "interval_seconds": 10}, "interval"),
    ],
)
def test_ipaws_params_are_checked(tmp_path: Path, params: dict[str, Any], field: str) -> None:
    data = {**VALID, "alert_sources": [{**IPAWS, "params": params}]}
    with pytest.raises(campus.CampusConfigError, match=field):
        campus.load(write(tmp_path, data))


def test_public_campus_names_its_time_zone() -> None:
    assert campus.load().public()["timezone"] == "America/Indiana/Indianapolis"


def test_ipaws_defaults_to_the_weather_category(tmp_path: Path) -> None:
    (wx,) = campus.load(write(tmp_path, {**VALID, "alert_sources": [IPAWS]})).alert_sources
    assert (wx.category, wx.all_clear_words) == ("weather", ("Cancel",))


@pytest.mark.parametrize(
    ("data", "field"),
    [
        ({k: v for k, v in VALID.items() if k != "name"}, "name"),
        ({**VALID, "timezone": "Mars/Base"}, "timezone"),
        ({**VALID, "colour": "red"}, "colour"),
        (with_source(kind="carrier_pigeon"), "alert_sources[0].kind"),
        (with_source(kind="drill"), "alert_sources[0].kind"),
        (with_source(params={"url": "https://a.example.edu", "speed": 1}), "params.speed"),
        (with_source(params={}), "params.url"),
        (with_source(params={"url": "ftp://a.example.edu"}), "params.url"),
        (with_source(params={"url": "https://a.example.edu", "interval_seconds": 5}), "interval"),
        (with_source(enabled="yes"), "alert_sources[0].enabled"),
        (with_source(all_clear_words="Cancel"), "all_clear_words"),
        ({**VALID, "alert_sources": [VALID["alert_sources"][0]] * 2}, "alert_sources[1].name"),
    ],
)
def test_invalid_config_names_the_field(tmp_path: Path, data: dict[str, Any], field: str) -> None:
    with pytest.raises(campus.CampusConfigError, match=field.replace("[", r"\[")):
        campus.load(write(tmp_path, data))


@pytest.mark.parametrize(
    "params",
    [
        {"secret": "s3cr3t-value"},  # the value itself instead of its env name
        {"secret_env": "s3cr3t-value"},  # not an env name
    ],
)
def test_secret_values_are_refused(tmp_path: Path, params: dict[str, str]) -> None:
    data = {**VALID, "alert_sources": [{"name": "hook", "kind": "webhook", "params": params}]}
    with pytest.raises(campus.CampusConfigError, match=r"secret") as caught:
        campus.load(write(tmp_path, data))
    assert "s3cr3t-value" not in str(caught.value)  # errors never echo a secret


def test_missing_file_and_bad_yaml(tmp_path: Path) -> None:
    with pytest.raises(campus.CampusConfigError, match="not found"):
        campus.load(tmp_path / "missing.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("- just\n- a list\n")
    with pytest.raises(campus.CampusConfigError, match="mapping"):
        campus.load(bad)


def test_public_names_with_and_without_optional_titles(tmp_path: Path) -> None:
    iu = campus.load().public()
    assert {k: iu[k] for k in ("id", "name", "short_name", "institution", "console_title")} == {
        "id": "iu_bloomington",
        "name": "Indiana University Bloomington",
        "short_name": "IU Bloomington",
        "institution": "IU",
        "console_title": "IUPD demo console",
    }
    assert iu["theme"] == {"primary": "#9b1c31", "primary_dark": "#e8667a"}
    assert iu["map"] == {
        "center": [39.1678, -86.5245],
        "view": [[39.15, -86.548], [39.188, -86.495]],
        "service_area": [[39.0, -86.8], [39.4, -86.3]],
        "campus": {"lat": 39.1702, "lon": -86.5164, "radius_m": 1400},
    }
    assert iu["resources"] == [{"label": label, "url": url} for label, url in campus.IU_RESOURCES]
    shown = str(iu)
    assert "iu_rave_feed" not in shown and "_env" not in shown and "emergency.iu.edu/rave" in shown
    example = campus.load(write(tmp_path, VALID)).public()
    assert (example["institution"], example["console_title"]) == ("ESU", "ESU demo console")


def test_vendor_credential_header_and_env_go_together(tmp_path: Path) -> None:
    vendor: dict[str, Any] = {
        "name": "esu_vendor",
        "kind": "vendor_api",
        "params": {
            "url": "https://api.example.edu/alerts",
            "mapping": {"id": "id", "text": "t", "sent_at": "at"},
            "auth_header": "X-Api-Key",
        },
    }
    with pytest.raises(campus.CampusConfigError, match=r"params\.auth_env"):
        campus.load(write(tmp_path, {**VALID, "alert_sources": [vendor]}))
    vendor["params"]["mapping"] = {"id": "id", "text": "t"}  # sent_at missing
    del vendor["params"]["auth_header"]
    with pytest.raises(campus.CampusConfigError, match=r"mapping\.sent_at"):
        campus.load(write(tmp_path, {**VALID, "alert_sources": [vendor]}))


def test_iu_look_and_map_are_todays_values() -> None:
    config = campus.load()
    assert (config.theme.primary, config.theme.primary_dark) == ("#9b1c31", "#e8667a")
    assert config.map.center == (39.1678, -86.5245)
    assert config.map.view == ((39.15, -86.548), (39.188, -86.495))
    assert config.map.serves(39.17, -86.52) and not config.map.serves(41.88, -87.63)
    assert config.map.campus.radius_m == 1400


def test_look_and_map_default_to_iu(tmp_path: Path) -> None:
    config = campus.load(write(tmp_path, VALID))
    assert config.theme.primary == "#9b1c31"
    assert config.map.service_area == ((39.0, -86.8), (39.4, -86.3))


ELSEWHERE = {
    "center": [41.5, -90.5],
    "view": [[41.45, -90.6], [41.55, -90.4]],
    "service_area": [[41.3, -90.8], [41.7, -90.2]],
    "campus": {"lat": 41.5, "lon": -90.5, "radius_m": 900},
}


def test_another_campus_look_and_map(tmp_path: Path) -> None:
    data = {**VALID, "theme": {"primary": "#1F4E79"}, "map": ELSEWHERE}
    config = campus.load(write(tmp_path, data))
    assert config.theme.primary == "#1f4e79" and config.theme.primary_dark == "#e8667a"
    assert config.map.serves(41.5, -90.5) and not config.map.serves(39.17, -86.52)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"theme": {"primary": "crimson"}}, "theme.primary"),
        ({"theme": {"primary": "#f0e0d0"}}, "theme.primary"),  # cream text on cream: unreadable
        ({"theme": {"primary_dark": "#202020"}}, "theme.primary_dark"),  # ink text on near-black
        ({"theme": {"accent": "#000000"}}, "theme.accent"),
        ({"map": {**ELSEWHERE, "center": [41.6, -90.5]}}, "map.center"),
        ({"map": {**ELSEWHERE, "view": [[41.0, -90.6], [41.55, -90.4]]}}, "map.view"),
        ({"map": {**ELSEWHERE, "view": [[41.55, -90.4], [41.45, -90.6]]}}, "map.view"),
        ({"map": {**ELSEWHERE, "campus": {"lat": 41.5, "lon": -90.5, "radius_m": 50}}}, "radius_m"),
        (
            {"map": {**ELSEWHERE, "campus": {"lat": 41.69, "lon": -90.5, "radius_m": 4000}}},
            "map.campus",
        ),
        ({"map": {**ELSEWHERE, "center": [141.5, -90.5]}}, "map.center"),
        ({"map": {"zoom": 14}}, "map.zoom"),
    ],
)
def test_bad_look_or_map_names_the_field(
    tmp_path: Path, change: dict[str, Any], field: str
) -> None:
    with pytest.raises(campus.CampusConfigError, match=field.replace(".", r"\.")):
        campus.load(write(tmp_path, {**VALID, **change}))


def test_iu_event_nights_and_help_links() -> None:
    config = campus.load()
    assert config.event_nights == campus.EVENTS
    assert [label for label, _ in config.resources][2] == "IU's live alert page"
    assert config.resources == campus.IU_RESOURCES


def test_own_event_nights_and_help_links(tmp_path: Path) -> None:
    nights = tmp_path / "nights.yaml"
    nights.write_text(
        "events:\n  - {event_id: e1, name: Spring Fest, source: made up, nights: [2027-04-10]}\n"
    )
    links = [{"label": "ESU safety office", "url": "https://safety.example.edu/contacts"}]
    config = campus.load(
        write(tmp_path, {**VALID, "event_nights": str(nights), "resources": links})
    )
    assert config.event_nights == nights
    assert config.resources == (("ESU safety office", "https://safety.example.edu/contacts"),)


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"event_nights": "configs/nope.yaml"}, "event_nights"),
        ({"resources": []}, "resources"),
        (
            {"resources": [{"label": "x", "url": "http://safety.example.edu"}]},
            r"resources\[0\]\.url",
        ),
        ({"resources": [{"label": "x", "url": "javascript:alert(1)"}]}, r"resources\[0\]\.url"),
        (
            {"resources": [{"label": "x" * 61, "url": "https://a.example.edu"}]},
            r"resources\[0\]\.label",
        ),
        ({"resources": [{"label": "x", "url": "https://a.example.edu"}] * 9}, "resources"),
        ({"resources": [{"label": "x"}]}, r"resources\[0\]"),
    ],
)
def test_bad_event_nights_or_help_links_name_the_field(
    tmp_path: Path, change: dict[str, Any], field: str
) -> None:
    with pytest.raises(campus.CampusConfigError, match=field):
        campus.load(write(tmp_path, {**VALID, **change}))


def test_invalid_events_file_is_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("events:\n  - {event_id: e1, name: X, nights: [2027-04-10]}\n")  # no source
    with pytest.raises(campus.CampusConfigError, match="not a valid events file"):
        campus.load(write(tmp_path, {**VALID, "event_nights": str(bad)}))


def test_emergency_contacts_need_a_number_and_a_public_source(tmp_path: Path) -> None:
    good = [
        {
            "label": "ESU police",
            "tel": "+1 555-0100",
            "source": "https://safety.example.edu/contacts",
        }
    ]
    config = campus.load(write(tmp_path, {**VALID, "contacts": good}))
    assert config.contacts == (
        ("ESU police", "+1 555-0100", "https://safety.example.edu/contacts"),
    )
    assert config.public()["contacts"] == [
        {
            "label": "ESU police",
            "tel": "+1 555-0100",
            "source": "https://safety.example.edu/contacts",
        }
    ]
    for bad, field in (
        ({**good[0], "tel": "call us"}, r"contacts\[0\]\.tel"),
        ({**good[0], "tel": "tel:5550100"}, r"contacts\[0\]\.tel"),
        ({**good[0], "source": "http://safety.example.edu"}, r"contacts\[0\]\.source"),
        ({"label": "x", "tel": "911"}, r"contacts\[0\]"),
    ):
        with pytest.raises(campus.CampusConfigError, match=field):
            campus.load(write(tmp_path, {**VALID, "contacts": [bad]}))


def test_iu_contacts_come_from_ius_public_page() -> None:
    contacts = campus.load().contacts
    assert ("IUPD", "812-855-4111") in [(label, tel) for label, tel, _ in contacts]
    assert all(source.startswith("https://protect.iu.edu/") for _, _, source in contacts)


def test_crowd_reports_default_on_and_must_be_true_or_false(tmp_path: Path) -> None:
    """v26: the owner can keep Crowded here reports off for a campus."""
    assert campus.parse(VALID).crowd_reports is True
    assert campus.parse({**VALID, "crowd_reports": False}).crowd_reports is False
    with pytest.raises(campus.CampusConfigError, match="crowd_reports: must be true or false"):
        campus.parse({**VALID, "crowd_reports": "no"})
