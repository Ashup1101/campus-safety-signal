// The campus this deployment serves (GET /api/campus): names, brand colors, map area and help links.
// IU's values render first and stay when the server is older or offline. Pure helpers only (tested
// with node --test); the React hook lives in client.ts. Same Campus, IU and withDefaults as the
// website's lib/campus.ts.

export interface Campus {
  id: string;
  name: string;
  short_name: string;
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
}

export const IU: Campus = {
  id: "iu_bloomington",
  name: "Indiana University Bloomington",
  short_name: "IU Bloomington",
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
};

const HEX = /^#[0-9a-fA-F]{6}$/;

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
  return {
    id: text(f.id, IU.id),
    name: text(f.name, IU.name),
    short_name: text(f.short_name, IU.short_name),
    institution: text(f.institution, IU.institution),
    console_title: text(f.console_title, IU.console_title),
    theme: { primary: theme.primary, primary_dark: theme.primary_dark },
    map: f.map && Array.isArray(f.map.center) && Array.isArray(f.map.view) ? f.map : IU.map,
    resources: links.length ? links : IU.resources,
  };
}

/** NativeWind CSS variables for the brand color (identity only: live alerts are told apart by
 * structure and words). tailwind.config.js reads them; global.css holds IU's values. */
export function themeVars(theme: Campus["theme"]): Record<string, string> {
  return { "--color-primary": theme.primary, "--color-primary-dark": theme.primary_dark };
}

/** The brand color for icons drawn in code (not by className). */
export function brandColor(theme: Campus["theme"], dark: boolean): string {
  return dark ? theme.primary_dark : theme.primary;
}

/** A react-native-maps region around the campus's map center. */
export function region(campus: Campus, delta: number) {
  const [latitude, longitude] = campus.map.center;
  return { latitude, longitude, latitudeDelta: delta, longitudeDelta: delta };
}

/** The campus circle used by the inside / nearby / away band. */
export function campusArea(campus: Campus): { lat: number; lon: number; radius_m: number } {
  return { ...campus.map.campus };
}

/** The place name in messages ("Bloomington" from "IU Bloomington"). */
export function placeName(campus: Campus): string {
  const prefix = `${campus.institution} `;
  return campus.short_name.startsWith(prefix) ? campus.short_name.slice(prefix.length) : campus.short_name;
}

/** Whether a point lies in the campus's service area (where zones and area checks work). */
export function serves(campus: Campus, lat: number, lon: number): boolean {
  const [[south, west], [north, east]] = campus.map.service_area;
  return south <= lat && lat <= north && west <= lon && lon <= east;
}

/** The demo home point when it lies in this campus's area, else the campus's map center. */
export function homeFor(campus: Campus, demoHome: { lat: number; lon: number }): { lat: number; lon: number } {
  if (serves(campus, demoHome.lat, demoHome.lon)) return demoHome;
  return { lat: campus.map.center[0], lon: campus.map.center[1] };
}
