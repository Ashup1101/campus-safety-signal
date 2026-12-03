// Busy now (v25): the app side of the anonymous, opt-in busy count. Pure helpers, tested in
// busyNow.test.mjs. The phone's point goes out once per check-in and is never kept anywhere.

export type MapLayer = "activity" | "busy" | "weather";

/** Ask once: a student who opens the Busy now layer and has never answered. Parents never share,
 *  and anyone who said no or turned it off is not asked again (Settings has the switch). */
export function askBusyConsent(role: "student" | "parent", state: string, layer: MapLayer): boolean {
  return role === "student" && layer === "busy" && state === "not_asked";
}
