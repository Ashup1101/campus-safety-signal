// The campus this deployment serves (GET /api/campus): names, brand colors, map area and help links.
// IU's values render first and stay when the server is older or offline. Identical copy in the web
// and mobile apps (pytest drift test); each app keeps its own helpers next to it. No imports, so
// node --test can load it directly.

export interface Campus {
  id: string;
  name: string;
  short_name: string;
  timezone: string; // IANA zone: weather "Until" times are shown in campus time
  institution: string;
  console_title: string;
  theme: { primary: string; primary_dark: string };
  map: {
    center: [number, number]; // [lat, lon]
    view: [[number, number], [number, number]]; // [[south, west], [north, east]]
    service_area: [[number, number], [number, number]];
    campus: { lat: number; lon: number; radius_m: number };
  };
  resources: { label: string; url: string }[];
  contacts: { label: string; tel: string; source: string }[]; // 911 is added first by the apps
}

const IU_CONTACTS = "https://protect.iu.edu/emergency-continuity/emergency-contacts/iub.html";

export const IU: Campus = {
  id: "iu_bloomington",
  name: "Indiana University Bloomington",
  short_name: "IU Bloomington",
  timezone: "America/Indiana/Indianapolis",
  institution: "IU",
  console_title: "IUPD demo console",
  theme: { primary: "#9b1c31", primary_dark: "#e8667a" },
  map: {
    center: [39.1678, -86.5245],
    view: [
      [39.15, -86.548],
      [39.188, -86.495],
    ],
    service_area: [
      [39.0, -86.8],
      [39.4, -86.3],
    ],
    campus: { lat: 39.1702, lon: -86.5164, radius_m: 1400 },
  },
  resources: [
    {
      label: "IU Notify alerts and the Guardian app",
      url: "https://protect.iu.edu/emergency-continuity/emergency-alerts/guardian-app.html",
    },
    {
      label: "IU Bloomington emergency contacts and night escort",
      url: "https://protect.iu.edu/emergency-continuity/emergency-contacts/iub.html",
    },
    { label: "IU's live alert page", url: "https://emergency.iu.edu/rave/index.html" },
  ],
  contacts: [
    { label: "IUPD", tel: "812-855-4111", source: IU_CONTACTS },
    { label: "Sexual Assault Crisis Line", tel: "812-855-8900", source: IU_CONTACTS },
    { label: "Crisis and Suicide Hotline", tel: "812-855-5711", source: IU_CONTACTS },
  ],
};

const HEX = /^#[0-9a-fA-F]{6}$/;
const TEL = /^\+?[0-9][0-9 ()-]{2,19}$/;

/** A server answer merged over IU's values, field by field: an older server (names only) or a
 * malformed value keeps IU's. Colors must be #rrggbb and links https, whatever the server says. */
export function withDefaults(found: unknown): Campus {
  if (!found || typeof found !== "object") return IU;
  const f = found as Partial<Campus>;
  const text = (v: unknown, d: string) => (typeof v === "string" && v.trim() ? v : d);
  const theme =
    f.theme && HEX.test(f.theme.primary) && HEX.test(f.theme.primary_dark) ? f.theme : IU.theme;
  const links = Array.isArray(f.resources)
    ? f.resources.filter((r) => typeof r?.label === "string" && /^https:\/\//.test(r?.url ?? ""))
    : [];
  // Another campus never inherits IU's numbers: only an IU answer without contacts (older server)
  // falls back to them. Numbers must be digits, spaces, dashes or +; sources https.
  const contacts = Array.isArray(f.contacts)
    ? f.contacts.filter(
        (c) =>
          typeof c?.label === "string" &&
          c.label.trim() &&
          TEL.test(c?.tel ?? "") &&
          /^https:\/\//.test(c?.source ?? ""),
      )
    : text(f.id, IU.id) === IU.id
      ? IU.contacts
      : [];
  return {
    id: text(f.id, IU.id),
    name: text(f.name, IU.name),
    short_name: text(f.short_name, IU.short_name),
    timezone: text(f.timezone, IU.timezone),
    institution: text(f.institution, IU.institution),
    console_title: text(f.console_title, IU.console_title),
    theme: { primary: theme.primary, primary_dark: theme.primary_dark },
    map: f.map && Array.isArray(f.map.center) && Array.isArray(f.map.view) ? f.map : IU.map,
    resources: links.length ? links : IU.resources,
    contacts,
  };
}
