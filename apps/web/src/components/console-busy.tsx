"use client";

import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/client";
import {
  busyHeadline,
  busyLevelWords,
  crowdSwitchWords,
  crowdedHeadline,
  crowdedPlaceWords,
  type ConsoleBusy,
} from "@/lib/console";

const REFRESH_MS = 3 * 60 * 1000; // the server updates the list every 3 minutes

/** Busy now for the console: places and blocks with 5 or more students sharing, as levels. Never
 *  a count under 5, never who; every configured place is listed so the set is easy to check. */
export function ConsoleBusy({ token }: { token: string }) {
  const [busy, setBusy] = useState<ConsoleBusy | null>(null);
  const [confirmOff, setConfirmOff] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const load = useCallback(
    () => api<ConsoleBusy>("/api/console/busy", token).then(setBusy, () => {}),
    [token],
  );
  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);
  const flip = (state: "on" | "off") =>
    api<{ enabled: boolean }>(`/api/console/crowd-switch/${state}`, token, { method: "POST" }).then(
      (s) => {
        setConfirmOff(false);
        setDone(s.enabled ? "Crowded here is back on. It starts with no reports." : "Crowded here is off. Every report was forgotten.");
        load();
      },
      () => setDone("Couldn't change the Crowded here switch. Try again."),
    );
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
      {busy.reports_enabled !== undefined && (
        <div className="space-y-2">
          <h3 className="font-medium">Students say crowded</h3>
          <div className="flex flex-wrap items-center gap-3 rounded-field border p-3">
            <span className="font-medium">{crowdSwitchWords(busy)}</span>
            {busy.reports_enabled && !confirmOff && (
              <Button variant="outline" onClick={() => setConfirmOff(true)}>
                Turn Crowded here off
              </Button>
            )}
            {busy.reports_enabled && confirmOff && (
              <>
                <span>Stop reports and forget every report now?</span>
                <Button onClick={() => flip("off")}>Yes, turn off</Button>
                <Button variant="outline" onClick={() => setConfirmOff(false)}>
                  Cancel
                </Button>
              </>
            )}
            {!busy.reports_enabled && busy.reports_configured !== false && (
              <Button variant="outline" onClick={() => flip("on")}>
                Turn Crowded here back on
              </Button>
            )}
          </div>
          {done && <p role="status">{done}</p>}
          {busy.reports_enabled && (
            <>
              <p aria-live="polite">{crowdedHeadline(busy.reported ?? [])}</p>
              {(busy.reported ?? []).length > 0 && (
                <ul className="divide-y rounded-field border">
                  {(busy.reported ?? []).map((p) => (
                    <li key={`${p.kind}-${p.id}`} className="px-3 py-2">
                      {crowdedPlaceWords(p)}
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      )}
      <p className="text-caption text-muted-foreground">
        From students who chose to share while the app is open. Shows only where 5 or more are,
        never who; nothing is stored. A place shows as crowded once 5 students report it within
        20 minutes. Updated {new Date(busy.updated).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}.
      </p>
    </div>
  );
}
