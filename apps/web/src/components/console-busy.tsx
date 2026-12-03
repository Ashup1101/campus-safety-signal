"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/client";
import { busyHeadline, busyLevelWords, type ConsoleBusy } from "@/lib/console";

const REFRESH_MS = 3 * 60 * 1000; // the server updates the list every 3 minutes

/** Busy now for the console: places and blocks with 5 or more students sharing, as levels. Never
 *  a count under 5, never who; every configured place is listed so the set is easy to check. */
export function ConsoleBusy({ token }: { token: string }) {
  const [busy, setBusy] = useState<ConsoleBusy | null>(null);
  useEffect(() => {
    const load = () => api<ConsoleBusy>("/api/console/busy", token).then(setBusy, () => {});
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [token]);
  if (busy === null) {
    return <p className="text-body text-muted-foreground">Loading…</p>;
  }
  return (
    <div className="space-y-3 text-body">
      <p aria-live="polite" className="font-medium">
        {busyHeadline(busy)}
      </p>
      {busy.blocks.length > 0 && (
        <div>
          <h3 className="font-medium">Street blocks</h3>
          <ul className="mt-1 divide-y rounded-field border">
            {busy.blocks.map((b) => (
              <li key={b.id} className="flex justify-between gap-3 px-3 py-2">
                <span>{b.name || b.id}</span>
                <span className="font-medium">{busyLevelWords(b.level)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div>
        <h3 className="font-medium">Places in the campus config</h3>
        <ul className="mt-1 divide-y rounded-field border">
          {busy.places.map((p) => (
            <li key={p.id} className="flex justify-between gap-3 px-3 py-2">
              <span>{p.name}</span>
              <span className={p.level ? "font-medium" : "text-muted-foreground"}>{busyLevelWords(p.level)}</span>
            </li>
          ))}
        </ul>
      </div>
      <p className="text-caption text-muted-foreground">
        From students who chose to share while the app is open. Shows only where 5 or more are,
        never who; nothing is stored. Updated {new Date(busy.updated).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.
      </p>
    </div>
  );
}
