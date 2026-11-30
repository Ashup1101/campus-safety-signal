// Website helpers for the campus look (colors, map view, police name). The campus data and IU's
// defaults live in shared/campus.ts.
import type { Campus } from "@/shared/campus";

const HEX = /^#[0-9a-fA-F]{6}$/; // checked again here: this string goes into a style sheet

/** CSS that puts the campus's brand color on the page in light and dark mode (identity only:
 * live alerts are told apart by structure and words, never by this color). */
export function themeCss(theme: Campus["theme"]): string {
  if (!HEX.test(theme.primary) || !HEX.test(theme.primary_dark)) return "";
  return (
    `:root{--primary:${theme.primary};--ring:${theme.primary};}` +
    `@media (prefers-color-scheme: dark){:root{--primary:${theme.primary_dark};--ring:${theme.primary_dark};}}`
  );
}

/** Where the map opens, in MapLibre's [lon, lat] order. */
export function mapCenter(campus: Campus): [number, number] {
  return [campus.map.center[1], campus.map.center[0]];
}

/** The map's limits, in MapLibre's [west, south, east, north] order. */
export function mapBounds(campus: Campus): [number, number, number, number] {
  const [[south, west], [north, east]] = campus.map.view;
  return [west, south, east, north];
}

/** The campus police name for headings ("IUPD" from "IUPD demo console"). */
export function policeName(campus: Campus): string {
  return campus.console_title.replace(/(^|\s+)(demo\s+)?console$/i, "").trim() || campus.institution;
}
