// Crowded here (v26): the app side of one-tap crowd reports. Pure helpers, tested in
// crowdReport.test.mjs. The phone's point goes out once with the report and is never kept.

import type { MapLayer } from "./mapLayers";

export type ReportResult =
  | { kind: "sent"; place: string; until: string }
  | { kind: "limited"; detail: string }
  | { kind: "not_near" | "switched_off" | "no_permission" | "offline" | "failed" };

export const REPORT_BUTTON = "Crowded here?";
export const REPORT_LABEL = "Report this place as crowded";
export const UNDO_LABEL = "Undo my crowded report";
export const EXPLAINER_KEY = "crowd-explainer-seen";
export const EXPLAINER = {
  title: "Report a crowded place?",
  body: "Your location is used once to find the place you're at, then dropped. A place shows as crowded only when 5 students say so in 20 minutes, and never who.",
  report: "Report",
  notNow: "Not now",
};

/** Students on the Busy now layer, while reports are on (a server before v26 says nothing). */
export function canReport(role: "student" | "parent", layer: MapLayer, enabled: boolean | undefined): boolean {
  return role === "student" && layer === "busy" && enabled !== false;
}

export function explainerNeeded(seen: string | null): boolean {
  return seen !== "yes";
}

/** What the server's answer means (status and JSON body of POST /api/crowd-reports). */
export function resultFromResponse(status: number, body: { place?: string; until?: string; detail?: string }): ReportResult {
  if (status === 200 && body.place && body.until) return { kind: "sent", place: body.place, until: body.until };
  if (status === 409) return { kind: "not_near" };
  if (status === 429 && body.detail) return { kind: "limited", detail: body.detail };
  if (status === 403 && body.detail?.includes("switched off")) return { kind: "switched_off" };
  return { kind: "failed" };
}

/** The sentence the app shows and VoiceOver reads for a result. */
export function resultWords(result: ReportResult): string {
  switch (result.kind) {
    case "sent":
      return `Thanks. ${result.place} is counted for 20 minutes. It shows once 5 students say so.`;
    case "limited":
      return result.detail;
    case "not_near":
      return "You're not at a place we count right now, so nothing was sent.";
    case "switched_off":
      return "Crowded reports are switched off.";
    case "no_permission":
      return "To report, allow location for this app in Settings. Nothing was sent.";
    case "offline":
      return "You're offline, so nothing was sent. Try again when you're connected.";
    case "failed":
      return "Couldn't send your report, so nothing was counted.";
  }
}

/** Undo is offered while the sent report still counts. */
export function canUndo(result: ReportResult | null, now: number): boolean {
  return result?.kind === "sent" && Date.parse(result.until) > now;
}
