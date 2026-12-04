// Shapes of the console API (web only: students and parents never reach the console).

import type { Geometry } from "geojson";

export type Level = "quiet" | "elevated" | "high";

export interface ForecastZone {
  zonecode: string;
  expected: number;
  level: Level;
  reason: string;
}

export interface OutlookNight {
  night: string;
  event: string | null;
  campus_expected: number;
}

export interface Forecasts {
  note: string;
  run_id: string | null;
  method: "model" | "rule" | null;
  method_words: string | null;
  tonight: { night: string | null; zones: ForecastZone[] };
  outlook: {
    nights: OutlookNight[];
    zones: { zonecode: string; nights: { night: string; expected: number; level: Level }[] }[];
  };
  scorecard: {
    method: string;
    model: string | null;
    trained_at: string;
    scores: Record<string, Record<string, number> | null>;
    split_rows: Record<string, number>;
  } | null;
}

export interface ZoneShapes {
  type: "FeatureCollection";
  features: { type: "Feature"; properties: { zonecode: string }; geometry: Geometry }[];
}

/** The night the map shows: tonight when the forecast covers it, else its first night. */
export function mapNight(f: Forecasts): { night: string | null; tonight: boolean } {
  if (f.tonight.night) return { night: f.tonight.night, tonight: true };
  return { night: f.outlook.nights[0]?.night ?? null, tonight: false };
}

/** Level and expected calls per zone for one night of the outlook. */
export function zoneLevels(f: Forecasts, night: string | null): Map<string, { level: Level; expected: number }> {
  const found = new Map<string, { level: Level; expected: number }>();
  for (const zone of f.outlook.zones) {
    const hit = zone.nights.find((n) => n.night === night);
    if (hit) found.set(zone.zonecode, { level: hit.level, expected: hit.expected });
  }
  return found;
}

export function nightLabel(night: string): string {
  return new Date(`${night}T12:00:00`).toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
  });
}

export interface DatabaseInfo {
  backend: "sqlite" | "postgres";
  label: string;
  schema_version: number | null;
  sign_in: string;
  email: string;
  emails: Record<string, number>;
  auth_deletions_waiting: number;
}

export interface PushCounts {
  devices: number;
  sent: number;
  delivered: number;
  waiting_for_receipt: number;
  failed: Record<string, number>;
}

export interface SourceHealth {
  source: string;
  label: string;
  expected_hours: number;
  last_stored_at: string | null;
  copies: number;
  state: "fresh" | "stale" | "failing" | "never";
  error_kind: string | null;
}

export interface AlertMetrics {
  days: number;
  alerts: number;
  latency: Record<"web" | "ios", { median_s: number | null; p95_s: number | null; deliveries: number }>;
  corrections: number;
  corrections_per_100: number | null;
  duplicates: number;
  duplicates_per_100: number | null;
}

/** "every 36 hours", "every 3 days", "every 90 days", "every year". */
export function cadenceWords(hours: number): string {
  if (hours >= 8760) return "every year";
  if (hours > 48) return `every ${Math.round(hours / 24)} days`;
  return `every ${hours} hours`;
}

export function errorWords(kind: string | null): string | null {
  if (!kind) return null;
  if (kind === "parse_error") return "the newest copy could not be read";
  if (kind.startsWith("http_")) return `the site answered with error ${kind.slice(5)}`;
  return "the newest copy has a problem";
}

export interface GapRow {
  gap_id: string;
  source: string;
  span_start: string | null;
  span_end: string | null;
  span_days: number | null;
  real_days_covered: number | null;
  real_incidents: number | null;
  reason: string;
  synthetic_rows?: number;
  synthetic_seeds?: number;
  planted_anomalies?: number;
}

export interface CrossCheck {
  note: string;
  rows: {
    month: string;
    zonecode: string;
    category: string;
    iu_count: number;
    bpd_count: number;
  }[];
  calibration: {
    period_year: number;
    period_month: number;
    reported_calls: number;
    feed_calls: number;
    pct_difference: number | null;
  }[];
}

export interface ArchiveYear {
  year: number;
  listed: number;
  parsed: number;
  failed: number;
  not_fetched: number;
}

/** Cross-check rows summed over zones: one row per month and category, newest months first. */
export function monthlyTotals(rows: CrossCheck["rows"], months = 12) {
  const byKey = new Map<
    string,
    { month: string; category: string; iu: number; bpd: number }
  >();
  for (const r of rows) {
    const key = `${r.month}|${r.category}`;
    const hit = byKey.get(key) ?? {
      month: r.month,
      category: r.category,
      iu: 0,
      bpd: 0,
    };
    hit.iu += r.iu_count;
    hit.bpd += r.bpd_count;
    byKey.set(key, hit);
  }
  const recent = [...new Set(rows.map((r) => r.month))]
    .sort()
    .reverse()
    .slice(0, months);
  return [...byKey.values()]
    .filter((t) => recent.includes(t.month))
    .sort(
      (a, b) =>
        b.month.localeCompare(a.month) || a.category.localeCompare(b.category),
    );
}

export const REAL_ONLY_KEY = "console.realOnly";

/** The remembered real-only choice (default on); storage may be blocked, so never throw. */
export function readRealOnly(): boolean {
  try {
    return window.localStorage.getItem(REAL_ONLY_KEY) !== "false";
  } catch {
    return true;
  }
}

export function saveRealOnly(value: boolean): void {
  try {
    window.localStorage.setItem(REAL_ONLY_KEY, String(value));
  } catch {
    // a private window: the choice lasts for this page only
  }
}

export interface TrendWeek {
  week: string;
  zonecode: string;
  calls: number;
  calls_last_year: number;
}

/** Zones ordered by calls in the shown weeks, busiest first. */
export function trendZones(rows: TrendWeek[]): string[] {
  const totals = new Map<string, number>();
  for (const r of rows) totals.set(r.zonecode, (totals.get(r.zonecode) ?? 0) + r.calls);
  return [...totals.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([z]) => z);
}

export interface ReassuranceCounts {
  check_ins: Record<string, number>;
  are_you_ok: Record<string, number>;
  arrived_home: { sent: number };
}

const OUTCOME_WORDS: Record<string, string> = {
  answered: "answered",
  unverified: "could not be verified",
  declined: "check-ins off",
  unreachable: "phone not reached",
  ok: "said OK",
  call_me: "asked for a call",
  off: "nudges off",
  no_answer: "no answer in 10 min",
};

/** "3 answered, 1 phone not reached" or "none yet". */
export function outcomeWords(counts: Record<string, number>): string {
  const parts = Object.entries(counts)
    .filter(([, n]) => n > 0)
    .map(([state, n]) => `${n} ${OUTCOME_WORDS[state] ?? state}`);
  return parts.length ? parts.join(", ") : "none yet";
}

export interface QueuedNote {
  id: number;
  thread_id: string;
  tag: string;
  text: string | null;
  state: "held" | "hidden";
  reports: number;
  created_at: string;
}

/** One configured official alert source (GET /api/console/sources). */
export interface AlertSourceRow {
  name: string;
  kind: "web_page" | "cap_rss" | "webhook" | "email" | "vendor_api" | "ipaws";
  enabled: boolean;
  test_only: boolean;
  state: "on" | "off" | "missing_secret";
  status: "Fresh" | "Error" | "Late" | "Down" | "Off";
  since: string | null; // when the source became Late, Down or Error (v22)
  last_checked: string | null;
  last_status: number | null;
  last_changed: string | null;
  last_error: string | null;
  rejected: Record<string, number>;
}

const SOURCE_KINDS: Record<AlertSourceRow["kind"], string> = {
  web_page: "Alert page",
  cap_rss: "CAP / RSS feed",
  webhook: "Webhook",
  email: "Email inbox",
  vendor_api: "Vendor API",
  ipaws: "FEMA weather warnings",
};

const SOURCE_ERRORS: Record<string, string> = {
  fetch: "could not reach it",
  robots_blocked: "its robots.txt does not allow us",
  layout: "its format changed",
  too_long: "an alert was too long to relay",
  mapping: "an item was missing a mapped field",
  missing_secret: "its secret is not set",
  schema: "a request was not in the expected form",
};

/** Loading is never empty: a list that has not answered yet is "loading", never "empty". */
export function listState(loaded: boolean, count: number): "loading" | "empty" | "ready" {
  if (!loaded) return "loading";
  return count === 0 ? "empty" : "ready";
}

/** Plain words for an alert source row: its kind, and why it is off or failing (never colour alone). */
export function alertSourceWords(row: AlertSourceRow): { kind: string; why: string | null } {
  const kind = SOURCE_KINDS[row.kind] ?? row.kind;
  if (row.state === "off") return { kind, why: row.enabled ? "live feeds are off" : "turned off in the campus config" };
  if (row.last_error) return { kind, why: SOURCE_ERRORS[row.last_error] ?? "the last check failed" };
  return { kind, why: null };
}

// The latency board's alert name: a weather warning shows its event and how it ended (v22).
export function alertName(row: { event?: string | null; status: string }, fallback: string): string {
  if (!row.event) return fallback;
  const status = row.status.toLowerCase();
  const ended = status === "expired" ? " · Expired" : status === "cancel" ? " · Cancelled" : "";
  return `${row.event}${ended}`;
}

/** Sources that are Down, for the overview banner: names in plain words with since when (v22). */
export function downSources(rows: AlertSourceRow[] | null): { name: string; since: string | null; why: string | null }[] {
  return (rows ?? [])
    .filter((row) => row.status === "Down")
    .map((row) => ({ name: row.name, since: row.since, why: row.last_error ? (SOURCE_ERRORS[row.last_error] ?? "the last check failed") : null }));
}

/** "Down since 9:42 PM (could not reach it)" style words for a source's state (never colour alone). */
export function stateWords(row: Pick<AlertSourceRow, "status" | "since">): string {
  if (!row.since || row.status === "Fresh" || row.status === "Off") return row.status;
  const at = new Date(row.since).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  return `${row.status} since ${at}`;
}

/** A live comment waiting for a moderator (v24): words, alert and state; never who wrote it. */
export interface QueuedComment {
  id: number;
  thread_id: string;
  text: string;
  minutes_ago: number;
  state: "held" | "hidden" | "visible";
  role: string;
  open: boolean;
}

export function commentQueueWords(c: Pick<QueuedComment, "state" | "minutes_ago" | "role" | "open">): string {
  const why = c.state === "held" ? "Held: alarming words" : "Hidden: reports or a moderator";
  const when = c.minutes_ago < 1 ? "just now" : `${c.minutes_ago} min ago`;
  const closed = c.open ? "" : " Comments are closed on this alert.";
  return `${why}. Posted ${when} by a ${c.role} nearby (not shown).${closed}`;
}

/** A person the spam watchdog paused from posting (v24): role, until when, and why. */
export interface WatchdogPause {
  account: string;
  role: string;
  until: string;
  reason: string;
}

// Busy now (v25): the console's list. Levels only; a configured place under 5 shows no level.
export type BusyLevelWord = "busy" | "very_busy";
export interface ConsoleBusy {
  blocks: { id: string; name: string; level: BusyLevelWord }[];
  areas: { id: string; name: string; level: BusyLevelWord }[];
  updated: string;
  places: { id: string; name: string; level: BusyLevelWord | null }[];
  reported?: CrowdedPlace[]; // v26: places 5 or more students say are crowded
  reports_enabled?: boolean;
  reports_configured?: boolean; // false: the campus config keeps Crowded here off
}

// Crowded here (v26): place names only, never how many people reported.
export interface CrowdedPlace {
  id: string;
  name: string;
  kind: "area" | "block";
}

export function crowdedHeadline(reported: CrowdedPlace[]): string {
  const n = reported.length;
  if (n === 0) return "No place has 5 or more students saying it's crowded.";
  return `Students say ${n} ${n === 1 ? "place is" : "places are"} crowded.`;
}

export function crowdedPlaceWords(place: CrowdedPlace): string {
  return `${place.name || place.id} (${place.kind === "area" ? "area" : "street block"})`;
}

export function crowdSwitchWords(busy: Pick<ConsoleBusy, "reports_enabled" | "reports_configured">): string {
  if (busy.reports_enabled === undefined) return "This server doesn't have Crowded here reports.";
  if (busy.reports_enabled) return "Crowded here reports are on.";
  if (busy.reports_configured === false) {
    return "Crowded here reports are off in the campus config, so they can't be turned on here.";
  }
  return "Crowded here reports are off. Students can't report, and no place shows as crowded.";
}

const BUSY_LEVEL_WORDS: Record<BusyLevelWord, string> = { busy: "Busy", very_busy: "Very busy" };

/** A place's level in words; a place under 5 people sharing is never given a number. */
export function busyLevelWords(level: BusyLevelWord | null): string {
  return level ? BUSY_LEVEL_WORDS[level] : "Fewer than 5 sharing";
}

/** One line for the top of the list. */
export function busyHeadline(busy: Pick<ConsoleBusy, "blocks" | "areas">): string {
  const count = busy.blocks.length + busy.areas.length;
  if (count === 0) return "No place has 5 or more students sharing right now.";
  return `${count} ${count === 1 ? "place is" : "places are"} busy now.`;
}

/** A weather warning in force, as the console's Weather tab gets it (v27). Rings are [lat, lon]. */
export interface ConsoleWarning {
  thread_id: string;
  event: string;
  source: string;
  sender_name: string | null;
  expires_at: string;
  polygons: number[][][];
  test: boolean;
}

export type WeatherLoad = "loading" | "ok" | "error";

/** The Weather tab's first line: never "none" until the list came back (no false all-clear). */
export function weatherHeadline(warnings: ConsoleWarning[] | null, load: WeatherLoad): string {
  if (warnings === null || (warnings.length === 0 && load !== "ok")) {
    return load === "error"
      ? "Couldn't check for weather warnings, so this is not an all-clear."
      : "Checking for weather warnings…";
  }
  if (warnings.length === 0) return "No weather warnings in force for this area.";
  return warnings.length === 1 ? "1 weather warning in force." : `${warnings.length} weather warnings in force.`;
}

const SOURCE_NAMES: Record<string, string> = { fema_ipaws: "FEMA IPAWS" };

/** One warning in the list: "Live" or "Drill" in words, its name, end time and who sent it. */
export function warningRow(w: ConsoleWarning, clock: (iso: string) => string) {
  const source = SOURCE_NAMES[w.source] ?? w.source;
  return {
    label: w.test ? "Drill" : "Live",
    title: w.event,
    until: `Until ${clock(w.expires_at)}`,
    from: w.sender_name ? `${w.sender_name} (${source})` : source,
  };
}

/** [[west, south], [east, north]] around every warning area, for the map to fit; null if none. */
export function warningBounds(warnings: ConsoleWarning[]): [[number, number], [number, number]] | null {
  const points = warnings.flatMap((w) => w.polygons.flat());
  if (points.length === 0) return null;
  const lats = points.map(([lat]) => lat);
  const lons = points.map(([, lon]) => lon);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}

export const WEATHER_REFRESH_MS = 60_000;

/** Under the headline after a failed refresh: the list kept is from the last good check. */
export function weatherStale(load: WeatherLoad, lastOk: number | null, clock: (iso: string) => string): string {
  if (load !== "error" || lastOk === null) return "";
  return `Couldn't refresh. This list is from ${clock(new Date(lastOk).toISOString())}.`;
}
