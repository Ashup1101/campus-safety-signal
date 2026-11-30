// Which live alert opens the full-screen pop-up: the newest live official (or drill) thread whose
// latest message this session has not shown yet. An update opens it again; an all-clear, a quiet
// thread or a reconstruction never does. Drills reach test accounts only (the server never sends
// them to anyone else). Pure, so node --test checks it; the caller passes threadsOf(alerts, now).
import type { AlertThread } from "./shared/api";

export function popupFor(
  threads: AlertThread[],
  seenAlertIds: ReadonlySet<string>,
): AlertThread | null {
  return (
    threads.find(
      (t) =>
        t.live &&
        (t.tone === "official" || t.tone === "drill") &&
        !seenAlertIds.has(t.latest.id),
    ) ?? null
  );
}
