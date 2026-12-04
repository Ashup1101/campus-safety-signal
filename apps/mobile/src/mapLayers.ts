// The map's three layers (v25): what each shows, in the order of the switch above the map.
import type { OpenWarning } from "./shared/api";
export type MapLayer = "activity" | "busy" | "weather";

export const LAYERS: { id: MapLayer; label: string; hint: string }[] = [
  { id: "activity", label: "Activity", hint: "Street activity from past reports, by time of night" },
  { id: "busy", label: "Busy now", hint: "Places where 5 or more students are right now, never who" },
  { id: "weather", label: "Weather", hint: "Weather warnings in force for this area" },
];

/** Marker props that put a label just above its point. Apple Maps ignores `anchor` (Google and
 *  Android only) and centers the view on the point, so iPhone needs `centerOffset` (points). */
export const MAP_LABEL_ABOVE = { anchor: { x: 0.5, y: 1.2 }, centerOffset: { x: 0, y: -14 } } as const;

/** Whether a layer's list came back: until it does, its empty line would be a guess, and for
 *  weather a false all-clear. A failed refresh keeps the last list it had ("ok"). */
export type LayerLoad = "loading" | "ok" | "error";

export const WEATHER_EMPTY = "No weather warnings for this area right now.";
export const WEATHER_CHECKING = "Checking for weather warnings…";
export const WEATHER_UNKNOWN = "Couldn't check for weather warnings right now, so this is not an all-clear.";

/** Each warning still in force, as the words the Weather layer shows: event name and end time
 *  (clock: campus time, shared/api campusTime); drills and replays say so. Ended ones are dropped
 *  even before the list refreshes. */
export function warningLines(
  warnings: OpenWarning[],
  clock: (iso: string) => string,
  now: number,
): { thread_id: string; title: string; until: string; test: boolean; polygons: number[][][] }[] {
  return warnings
    .filter((w) => Date.parse(w.expires_at) > now)
    .map((w) => ({
      thread_id: w.thread_id,
      title: w.test ? `${w.event} (drill)` : w.event,
      until: `Until ${clock(w.expires_at)}`,
      test: w.test,
      polygons: w.polygons,
    }));
}

/** What VoiceOver says for the Weather layer. */
export function weatherSummary(lines: { title: string; until: string }[], load: LayerLoad = "ok"): string {
  if (lines.length === 0) return load === "ok" ? WEATHER_EMPTY : load === "loading" ? WEATHER_CHECKING : WEATHER_UNKNOWN;
  return lines.map((l) => `${l.title}, ${l.until.toLowerCase()}.`).join(" ");
}
