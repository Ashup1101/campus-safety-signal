// Busy now (v25): the app side of the anonymous, opt-in busy count. Pure helpers, tested in
// busyNow.test.mjs. The phone's point goes out once per check-in and is never kept anywhere.

import type { MapLayer } from "./mapLayers";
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

/** Where an area's label sits: a circle's center, or the middle of a polygon's points. */
export function areaLabelPoint(area: BusyArea): { latitude: number; longitude: number } | null {
  if (area.circle) return { latitude: area.circle.lat, longitude: area.circle.lon };
  const points = area.polygon ?? [];
  if (points.length === 0) return null;
  const sum = points.reduce(([a, b], [lat, lon]) => [a + lat, b + lon], [0, 0]);
  return { latitude: sum[0] / points.length, longitude: sum[1] / points.length };
}

export const BUSY_EMPTY = "No place has 5 or more students sharing right now.";

/** What VoiceOver and the legend say: the busiest places by name, or the honest empty line. */
export function busySummary(busy: BusyNow | null): string {
  const places = [...(busy?.areas ?? []), ...(busy?.blocks ?? [])];
  if (places.length === 0) return BUSY_EMPTY;
  const named = (level: BusyLevel) => places.filter((p) => p.level === level && p.name).map((p) => p.name);
  const very = named("very_busy");
  const busyOnes = named("busy");
  return [very.length ? `Very busy: ${very.join(", ")}.` : "", busyOnes.length ? `Busy: ${busyOnes.join(", ")}.` : ""]
    .filter(Boolean)
    .join(" ");
}
