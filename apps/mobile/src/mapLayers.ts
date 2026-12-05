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

/** A map view: its centre and how many degrees it spans (react-native-maps' Region). */
export type MapRegion = { latitude: number; longitude: number; latitudeDelta: number; longitudeDelta: number };
type Point = { latitude: number; longitude: number };

const MIN_SPAN = 0.01; // about 1 km: a tiny warning still shows the streets around it
const MAX_SPAN = 1; // about 110 km: past this the warning fills the screen and campus vanishes

function bounds(rings: number[][][], points: Point[]) {
  const lats = [...rings.flat().map(([lat]) => lat), ...points.map((p) => p.latitude)];
  const lons = [...rings.flat().map(([, lon]) => lon), ...points.map((p) => p.longitude)];
  if (lats.length === 0) return null;
  return { south: Math.min(...lats), north: Math.max(...lats), west: Math.min(...lons), east: Math.max(...lons) };
}

const clamp = (x: number, lo: number, hi: number) => Math.min(Math.max(x, lo), hi);

/** The view that holds every warning ring and dot (the student's own), with `padding` times the
 *  room, plus `headroom` times their height above them. A warning bigger than MAX_SPAN is shown
 *  around the part nearest campus, not its middle. */
export function fitRegion(rings: number[][][], points: Point[], padding = 1.2, campus?: Point, headroom = 0): MapRegion | null {
  const b = bounds(rings, points);
  if (!b) return null;
  const north = b.north + (b.north - b.south) * headroom;
  const latSpan = (north - b.south) * padding;
  const lonSpan = (b.east - b.west) * padding;
  let latitude = (north + b.south) / 2;
  let longitude = (b.east + b.west) / 2;
  if ((latSpan > MAX_SPAN || lonSpan > MAX_SPAN) && campus) {
    latitude = clamp(campus.latitude, b.south, b.north);
    longitude = clamp(campus.longitude, b.west, b.east);
  }
  return {
    latitude,
    longitude,
    latitudeDelta: clamp(latSpan, MIN_SPAN, MAX_SPAN),
    longitudeDelta: clamp(lonSpan, MIN_SPAN, MAX_SPAN),
  };
}

function edges(view: MapRegion) {
  return {
    south: view.latitude - view.latitudeDelta / 2,
    north: view.latitude + view.latitudeDelta / 2,
    west: view.longitude - view.longitudeDelta / 2,
    east: view.longitude + view.longitudeDelta / 2,
  };
}

/** Whether any ring shows at least partly in this view. */
export function inView(rings: number[][][], view: MapRegion): boolean {
  const v = edges(view);
  return rings.some((ring) => {
    const r = bounds([ring], []);
    return r !== null && r.south <= v.north && r.north >= v.south && r.west <= v.east && r.east >= v.west;
  });
}

/** Whether every ring shows whole in this view (then fitting would only jolt the map). */
export function allInView(rings: number[][][], view: MapRegion): boolean {
  const v = edges(view);
  return rings.every((ring) => {
    const r = bounds([ring], []);
    return r === null || (r.south >= v.south && r.north <= v.north && r.west >= v.west && r.east <= v.east);
  });
}

/** Where a warning's label sits: the top middle of its ring, drawn just above it with
 *  MAP_LABEL_ABOVE, so the name never covers the area's middle or the student's own dot. */
export function weatherLabelPoint(ring: number[][]): Point | null {
  const b = bounds([ring], []);
  return b && { latitude: b.north, longitude: (b.west + b.east) / 2 };
}

// Room above the warnings, as a share of their height: their labels and "Back to campus" share the
// top of the map, so the labels sit below the button instead of under it.
const LABEL_ROOM = 0.3;

/** The view the Weather layer moves to: every warning in force plus the dots (the student's own,
 *  or linked students sharing), or null when there is none or all already show whole. */
export function weatherFit(
  lines: { polygons: number[][][] }[],
  view: MapRegion,
  points: Point[],
  campus: Point,
): MapRegion | null {
  const rings = lines.flatMap((l) => l.polygons).filter((ring) => ring.length > 0);
  if (rings.length === 0 || allInView(rings, view)) return null;
  // A dot too far away to share one view with the warnings (a phone far from campus) is left out:
  // fitting it too would zoom out to MAX_SPAN and shrink the warning to a speck.
  const near = points.filter((p) => {
    const both = bounds(rings, [p])!;
    return (both.north - both.south) * 1.3 <= MAX_SPAN && (both.east - both.west) * 1.3 <= MAX_SPAN;
  });
  return fitRegion(rings, near, 1.3, campus, LABEL_ROOM);
}

/** Whether the map has left the campus view: its centre is off screen, or it is zoomed far out. */
export function awayFromCampus(view: MapRegion, home: MapRegion): boolean {
  const v = edges(view);
  const centreShows = home.latitude >= v.south && home.latitude <= v.north && home.longitude >= v.west && home.longitude <= v.east;
  return !centreShows || view.latitudeDelta > home.latitudeDelta * 4;
}

export const BACK_WORDS = "Map back on campus.";

/** What VoiceOver hears when the map moves to the warnings. */
export function fitWords(count: number): string {
  return count === 1 ? "Map moved to show the weather warning." : `Map moved to show ${count} weather warnings.`;
}

/** The view for one warning chosen under the map: its rings only (null if it has ended). */
export function focusRegion(lines: { thread_id: string; polygons: number[][][] }[], id: string, campus: Point): MapRegion | null {
  const line = lines.find((l) => l.thread_id === id);
  return line ? fitRegion(line.polygons, [], 1.3, campus, LABEL_ROOM) : null;
}

export function focusWords(title: string): string {
  return `Map moved to show ${title}.`;
}
