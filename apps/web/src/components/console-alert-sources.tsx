"use client";

import { CircleAlert, CircleCheck, CircleDashed } from "lucide-react";
import { alertSourceWords, type AlertSourceRow } from "@/lib/console";

const ICONS = {
  Fresh: CircleCheck,
  Error: CircleAlert,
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

/** Every official alert source in the campus config: status in words (Fresh, Error, Off) with the
 * reason, when it last checked and when it last had something new. */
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
  return (
    <div className="overflow-x-auto">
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
                    {row.status}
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
