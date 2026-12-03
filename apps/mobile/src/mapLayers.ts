// The map's three layers (v25): what each shows, in the order of the switch above the map.
import type { OpenWarning } from "./shared/api";
export type MapLayer = "activity" | "busy" | "weather";

export const LAYERS: { id: MapLayer; label: string; hint: string }[] = [
  { id: "activity", label: "Activity", hint: "Street activity from past reports, by time of night" },
  { id: "busy", label: "Busy now", hint: "Places where 5 or more students are right now, never who" },
  { id: "weather", label: "Weather", hint: "Weather warnings in force for this area" },
];


export const WEATHER_EMPTY = "No weather warnings for this area right now.";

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
export function weatherSummary(lines: { title: string; until: string }[]): string {
  if (lines.length === 0) return WEATHER_EMPTY;
  return lines.map((l) => `${l.title}, ${l.until.toLowerCase()}.`).join(" ");
}
