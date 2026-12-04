// Busy now (v25): the app side of the anonymous, opt-in busy count. Pure helpers, tested in
// busyNow.test.mjs. The phone's point goes out once per check-in and is never kept anywhere.

import type { LayerLoad, MapLayer } from "./mapLayers";
import type { BusyArea, BusyLevel, BusyNow, SegmentFeature } from "./shared/api";

/** Ask once: a student who opens the Busy now layer and has never answered. Parents never share,
 *  and anyone who said no or turned it off is not asked again (Settings has the switch). */
export function askBusyConsent(role: "student" | "parent", state: string, layer: MapLayer): boolean {
  return role === "student" && layer === "busy" && state === "not_asked";
}

export const CHECK_IN_EVERY_MS = 3 * 60 * 1000; // the server refuses anything faster

/** Whether the phone should check in now: the student said yes, the app is on screen, and the
 *  last check-in was 3 minutes ago or more. Never in the background, never without consent. */
export function checkInDue(granted: boolean, appState: string, lastAt: number | null, now: number): boolean {
  if (!granted || appState !== "active") return false;
  return lastAt === null || now - lastAt >= CHECK_IN_EVERY_MS;
}


/** The street blocks to draw on the Busy now layer, each with its level (others are not drawn). */
export function busyBlocks(features: SegmentFeature[], busy: BusyNow | null): { feature: SegmentFeature; level: BusyLevel }[] {
  const levels = new Map((busy?.blocks ?? []).map((b) => [b.id, b.level]));
  return features.flatMap((feature) => {
    const level = levels.get(feature.id);
    return level ? [{ feature, level }] : [];
  });
}

const M_PER_DEGREE_LAT = 111_320;

/** Where an area's label sits: the top middle of the shape, drawn just above it (MAP_LABEL_ABOVE),
 *  so the name never covers the area, the busy blocks inside it or the student's own dot. */
export function areaLabelPoint(area: BusyArea): { latitude: number; longitude: number } | null {
  if (area.circle) {
    const { lat, lon, radius_m } = area.circle;
    return { latitude: lat + radius_m / M_PER_DEGREE_LAT, longitude: lon };
  }
  const points = area.polygon ?? [];
  if (points.length === 0) return null;
  const lons = points.map(([, lon]) => lon);
  return {
    latitude: Math.max(...points.map(([lat]) => lat)),
    longitude: (Math.min(...lons) + Math.max(...lons)) / 2,
  };
}

export const BUSY_EMPTY = "No place has 5 or more students sharing right now.";
export const BUSY_CHECKING = "Checking which places are busy…";
export const BUSY_UNKNOWN = "Couldn't check which places are busy right now.";

/** What VoiceOver and the legend say: the busiest places by name, or the honest empty line (only
 *  once the list has come back; before that, or if it never did, it says so). */
export function busySummary(busy: BusyNow | null, load: LayerLoad = "ok"): string {
  const places = [...(busy?.areas ?? []), ...(busy?.blocks ?? [])];
  if (places.length === 0) return load === "ok" ? BUSY_EMPTY : load === "loading" ? BUSY_CHECKING : BUSY_UNKNOWN;
  const named = (level: BusyLevel) => places.filter((p) => p.level === level && p.name).map((p) => p.name);
  const very = named("very_busy");
  const busyOnes = named("busy");
  return [very.length ? `Very busy: ${very.join(", ")}.` : "", busyOnes.length ? `Busy: ${busyOnes.join(", ")}.` : ""]
    .filter(Boolean)
    .join(" ");
}
