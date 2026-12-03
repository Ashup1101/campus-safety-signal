// Busy now (v25): the app side of the anonymous, opt-in busy count. Pure helpers, tested in
// busyNow.test.mjs. The phone's point goes out once per check-in and is never kept anywhere.

export type MapLayer = "activity" | "busy" | "weather";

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
