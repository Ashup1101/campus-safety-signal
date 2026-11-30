// App helpers for the campus look and place (colors, map regions, place names, home, band circle).
// The campus data and IU's defaults live in shared/campus.ts.
import type { Campus } from "./shared/campus";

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
