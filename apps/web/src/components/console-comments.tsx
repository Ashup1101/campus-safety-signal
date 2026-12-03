"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/client";
import { commentQueueWords, type QueuedComment, type WatchdogPause } from "@/lib/console";

/** Moderation for live comments under alerts (v24): held and hidden comments, newest first, with
 * show or hide, closing comments on one alert, and the switch for all comments. Writers are never
 * shown: only their role. */
export function ConsoleComments({ token }: { token: string }) {
  const [queue, setQueue] = useState<QueuedComment[] | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [confirmOff, setConfirmOff] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [paused, setPaused] = useState<WatchdogPause[]>([]);

  const load = useCallback(() => {
    api<{ enabled: boolean; comments: QueuedComment[] }>("/api/console/comments", token).then(
      (found) => {
        setQueue(found.comments);
        setEnabled(found.enabled);
      },
      () => setQueue([]),
    );
    api<{ paused: WatchdogPause[] }>("/api/console/watchdog", token).then(
      (found) => setPaused(found.paused),
      () => setPaused([]),
    );
  }, [token]);

  useEffect(load, [load]);

  const post = (path: string, words: string) =>
    api(path, token, { method: "POST" }).then(() => {
      setDone(words);
      setConfirmOff(false);
      load();
    });

  return (
    <div className="space-y-4 text-body">
      <div className="flex flex-wrap items-center gap-3 rounded-field border p-3">
        <span className="font-medium">
          Live comments are {enabled === null ? "…" : enabled ? "on" : "off everywhere"}
        </span>
        {enabled && !confirmOff && (
          <Button variant="outline" onClick={() => setConfirmOff(true)}>
            Turn comments off
          </Button>
        )}
        {enabled && confirmOff && (
          <>
            <span>Hide every comment and stop posting now?</span>
            <Button onClick={() => post("/api/console/comments-switch/off", "Comments are off everywhere.")}>
              Yes, turn off
            </Button>
            <Button variant="outline" onClick={() => setConfirmOff(false)}>
              Cancel
            </Button>
          </>
        )}
        {enabled === false && (
          <Button variant="outline" onClick={() => post("/api/console/comments-switch/on", "Comments are on again.")}>
            Turn comments back on
          </Button>
        )}
      </div>
      {done && <p role="status">{done}</p>}
      <div className="space-y-2">
        <h3 className="font-medium">Paused by the spam watchdog</h3>
        {paused.length === 0 ? (
          <p className="text-muted-foreground">Nobody is paused. The watchdog holds repeats, copies, random letters and promotion, and pauses someone after 3 in half an hour.</p>
        ) : (
          <ul className="divide-y rounded-field border">
            {paused.map((p) => (
              <li key={p.account} className="flex flex-wrap items-center gap-3 p-3">
                <span className="flex-1">
                  <span className="block">{p.reason}.</span>
                  <span className="block text-caption text-muted-foreground">
                    A {p.role} (not named), paused until{" "}
                    {new Date(p.until).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}.
                  </span>
                </span>
                <Button variant="outline" onClick={() => post(`/api/console/watchdog/${encodeURIComponent(p.account)}/lift`, "Pause lifted.")}>
                  Lift the pause
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
      {queue === null && <p className="text-muted-foreground">Loading the review queue…</p>}
      {queue?.length === 0 && <p className="text-muted-foreground">No comments waiting for review.</p>}
      {queue && queue.length > 0 && (
        <ul className="divide-y rounded-field border">
          {queue.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center gap-3 p-3">
              <span className="flex-1">
                <span className="block">&quot;{c.text}&quot;</span>
                <span className="block text-caption text-muted-foreground">{commentQueueWords(c)}</span>
              </span>
              <Button variant="outline" onClick={() => post(`/api/console/comments/${c.id}/show`, "Comment shown to everyone viewing the alert.")}>
                Show
              </Button>
              {c.state === "held" && (
                <Button variant="outline" onClick={() => post(`/api/console/comments/${c.id}/hide`, "Comment hidden.")}>
                  Hide
                </Button>
              )}
              <Button
                variant="outline"
                onClick={() =>
                  post(
                    `/api/console/threads/${encodeURIComponent(c.thread_id)}/comments/${c.open ? "close" : "open"}`,
                    c.open ? "Comments closed on that alert." : "Comments open again on that alert.",
                  )
                }
              >
                {c.open ? "Close comments on this alert" : "Reopen comments on this alert"}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
