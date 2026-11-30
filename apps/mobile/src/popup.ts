// Which live alert opens the full-screen pop-up: the newest live thread from an official source
// (or a drill, for test accounts only) whose latest message this session has not shown yet. An
// update opens it again; an all-clear or a quiet thread never does. Pure, so node --test checks it;
// the caller passes threadsOf(alerts, now).
import type { AlertThread } from "./shared/api";

export function popupFor(
  threads: AlertThread[],
  seenAlertIds: ReadonlySet<string>,
  isTest: boolean,
): AlertThread | null {
  return (
    threads.find(
      (t) =>
        t.live &&
        (t.tone === "official" || (t.tone === "drill" && isTest)) &&
        !seenAlertIds.has(t.latest.id),
    ) ?? null
  );
}
