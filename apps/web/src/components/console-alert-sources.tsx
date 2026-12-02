"use client";

import { CircleAlert, CircleCheck, CircleDashed, CircleX, Clock } from "lucide-react";
import { alertSourceWords, downSources, stateWords, type AlertSourceRow } from "@/lib/console";

const ICONS = {
  Fresh: CircleCheck,
  Error: CircleAlert,
  Late: Clock,
  Down: CircleX,
  Off: CircleDashed,
} as const;

function when(at: string | null): string {
  return at
    ? new Date(at).toLocaleString("en-US", {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "never";
}

/** Overview banner (v22): every Down alert source by name, since when and why, announced to screen
 * readers. Nothing is shown while every source answers. */
export function SourcesDownBanner({ rows }: { rows: AlertSourceRow[] | null }) {
  const down = downSources(rows);
  if (!down.length) return null;
  return (
    <div role="alert" className="mb-4 flex items-start gap-3 rounded-xl border-2 border-primary bg-card px-4 py-3 text-body">
      <CircleX className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden />
      <div>
        <p className="font-semibold">
          {down.length === 1 ? "An alert source is down" : `${down.length} alert sources are down`}
        </p>
        <ul className="mt-1 space-y-0.5 text-muted-foreground">
          {down.map((source) => (
            <li key={source.name}>
              <span className="font-medium text-foreground">{source.name}</span>:{" "}
              {stateWords({ status: "Down", since: source.since })}
              {source.why ? ` (${source.why})` : ""}
            </li>
          ))}
        </ul>
        <p className="mt-1 text-caption text-muted-foreground">Alerts from it may be late until it answers again. Details on the Health tab.</p>
      </div>
    </div>
  );
}

/** Every official alert source in the campus config: status in words (Fresh, Error, Late, Down,
 * Off) with since when and the reason, when it last checked and when it last had something new. */
export function ConsoleAlertSources({
  rows,
}: {
  rows: AlertSourceRow[] | null;
}) {
  if (!rows)
    return (
      <p className="text-body text-muted-foreground">Loading alert sources…</p>
    );
  if (!rows.length)
    return (
      <p className="text-body text-muted-foreground">
        No alert sources configured. Drills and replays are built in.
      </p>
    );
  const answering = rows.every((row) => row.status === "Fresh" || row.status === "Off");
  return (
    <div className="overflow-x-auto">
      {answering && <p className="mb-2 text-body text-muted-foreground">All alert sources answering.</p>}
      <table className="numerals w-full min-w-[560px] text-left text-body">
        <caption className="sr-only">
          Official alert sources and their status
        </caption>
        <thead className="text-caption text-muted-foreground">
          <tr className="border-b">
            <th scope="col" className="py-1 pr-3">
              Source
            </th>
            <th scope="col" className="py-1 pr-3">
              Kind
            </th>
            <th scope="col" className="py-1 pr-3">
              Status
            </th>
            <th scope="col" className="py-1 pr-3">
              Last checked
            </th>
            <th scope="col" className="py-1">
              Last new alert
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const { kind, why } = alertSourceWords(row);
            const Icon = ICONS[row.status];
            return (
              <tr key={row.name} className="border-t align-top">
                <td className="py-2 pr-3 font-medium">
                  {row.name}
                  {row.test_only && (
                    <span className="block text-caption font-normal text-muted-foreground">
                      Test accounts only
                    </span>
                  )}
                </td>
                <td className="py-2 pr-3">{kind}</td>
                <td className="py-2 pr-3">
                  <span className="inline-flex items-center gap-1.5 font-medium">
                    <Icon className="size-4" aria-hidden />
                    {stateWords(row)}
                  </span>
                  {why && (
                    <span className="block text-muted-foreground">{why}</span>
                  )}
                </td>
                <td className="py-2 pr-3">{when(row.last_checked)}</td>
                <td className="py-2">{when(row.last_changed)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
