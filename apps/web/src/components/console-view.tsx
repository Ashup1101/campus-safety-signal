"use client";

import {
  Clock3,
  History,
  Megaphone,
  MoonStar,
  PartyPopper,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ConsoleTabs } from "@/components/console-tabs";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  api,
  color,
  tokens,
  useCampus,
  useDark,
  useSocket,
  type Session,
} from "@/lib/client";
import { clockTime, type Clock, type Tone } from "@/shared/api";
import { alertName, listState } from "@/lib/console";

interface LatencyRow {
  id: string;
  thread_id: string;
  check_ins: number; // a count only: who checked in and what they said never reach the console
  kind: string;
  verification: "official" | "drill" | "reconstruction";
  status: string;
  official_at: string | null;
  received_at: string;
  web_at: string | null;
  ios_at: string | null;
  event?: string | null; // weather warnings: "Tornado Warning"
}

interface Replay {
  id: string;
  title: string;
  summary: string;
  sources: string[];
  alerts: number;
  first: string;
}

interface Coverage {
  gaps: {
    gap_id: string;
    source: string;
    start: string | null;
    end: string | null;
    fields: string[];
    reason: string;
  }[];
  iu_crime_log: {
    kind: "covered" | "gap";
    start: string;
    end: string;
    days: number;
  }[];
  bpd_calls_per_year: { year: number; calls: number }[];
  geocoding: { kind: keyof typeof KINDS; incidents: number; placed: number }[];
}

const KINDS = {
  street_segment: "Street stretches (corner and side)",
  address: "Addresses",
  block: "Blocks",
  place: "Buildings (no public source yet)",
  catch_all: "General areas (never mapped)",
};

function seconds(from: string | null, to: string | null): string {
  if (!from || !to) return "";
  const delta = (Date.parse(to) - Date.parse(from)) / 1000;
  if (Math.abs(delta) < 60) return `+${delta.toFixed(1)} s`;
  return `+${Math.floor(delta / 60)} min ${Math.round(delta % 60)} s`;
}

function toneOfRow(row: LatencyRow): Tone {
  if (row.verification !== "official") return row.verification;
  return row.status.toLowerCase() === "normal" ? "normal" : "official";
}

function LatencyBoard({
  rows,
  dark,
  loaded,
}: {
  rows: LatencyRow[];
  dark: boolean;
  loaded: boolean;
}) {
  if (!loaded)
    return <p className="text-body text-muted-foreground">Loading timings…</p>;
  if (rows.length === 0) {
    return (
      <p className="text-body text-muted-foreground">
        Send a drill or start a replay to see timings.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto">
      <table className="numerals w-full text-left text-body">
        <thead className="text-caption text-muted-foreground">
          <tr>
            <th className="py-2 pr-3 font-medium">Alert</th>
            <th className="py-2 pr-3 font-medium">IU / official time</th>
            <th className="py-2 pr-3 font-medium">Server got it</th>
            <th className="py-2 pr-3 font-medium">Parent screen</th>
            <th className="py-2 pr-3 font-medium">iPhone</th>
            <th className="py-2 font-medium">Family check-ins</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const tone = toneOfRow(row);
            // A reconstruction keeps IU's original time; its delays count from our relay.
            const start =
              row.verification === "reconstruction"
                ? row.received_at
                : row.official_at;
            const official =
              row.verification === "reconstruction" && row.official_at
                ? new Date(row.official_at).toLocaleString([], {
                    month: "short",
                    day: "numeric",
                    hour: "numeric",
                    minute: "2-digit",
                  })
                : clockTime(row.official_at);
            return (
              <tr key={row.id} className="border-t border-border">
                <td className="py-2 pr-3">
                  <span
                    className="font-medium"
                    style={{ color: color(tokens.alert[tone], dark) }}
                  >
                    {alertName(row, tokens.alert[tone].label)}
                  </span>
                </td>
                <td className="py-2 pr-3">{official}</td>
                <td className="py-2 pr-3">
                  {clockTime(row.received_at)}{" "}
                  {row.verification !== "reconstruction" && (
                    <span className="text-muted-foreground">
                      {seconds(row.official_at, row.received_at)}
                    </span>
                  )}
                </td>
                <td className="py-2 pr-3">
                  {clockTime(row.web_at)}{" "}
                  <span className="text-muted-foreground">
                    {seconds(start, row.web_at)}
                  </span>
                </td>
                <td className="py-2 pr-3">
                  {clockTime(row.ios_at)}{" "}
                  <span className="text-muted-foreground">
                    {seconds(start, row.ios_at)}
                  </span>
                </td>
                <td className="py-2 tabular-nums">{row.check_ins}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const FIRST_DAY = Date.parse("2011-09-01");

function CoveragePanel({
  coverage,
  dark,
}: {
  coverage: Coverage | null;
  dark: boolean;
}) {
  if (!coverage) return null;
  const last = Math.max(
    FIRST_DAY + 1,
    ...coverage.iu_crime_log.map((span) => Date.parse(span.end)),
  );
  const position = (iso: string) =>
    ((Date.parse(iso) - FIRST_DAY) / (last - FIRST_DAY)) * 100;
  const years = Array.from(
    { length: new Date(last).getFullYear() - 2011 + 1 },
    (_, i) => 2011 + i,
  );
  const most = Math.max(1, ...coverage.bpd_calls_per_year.map((y) => y.calls));
  return (
    <div className="flex flex-col gap-5">
      <div>
        <div className="mb-1 flex justify-between text-caption text-muted-foreground">
          <span>IU crime log, incident by incident</span>
          <span>teal = days we have</span>
        </div>
        <div className="relative h-6 overflow-hidden rounded-full bg-muted">
          {coverage.iu_crime_log
            .filter((span) => span.kind === "covered")
            .map((span) => (
              <div
                key={span.start}
                className="absolute inset-y-0"
                style={{
                  left: `${position(span.start)}%`,
                  width: `${Math.max(0.25, position(span.end) - position(span.start))}%`,
                  background: color(tokens.activity.quiet, dark),
                }}
              />
            ))}
        </div>
        <div className="mt-1 flex justify-between text-[10px] text-muted-foreground">
          {years
            .filter((y) => y % 2 === 1)
            .map((y) => (
              <span key={y}>{y}</span>
            ))}
        </div>
      </div>
      <ul className="flex flex-col gap-2 text-body">
        {coverage.gaps.map((gap) => (
          <li key={gap.gap_id} className="rounded-field bg-muted p-3">
            <div className="text-caption font-medium">
              {gap.start && gap.end
                ? `${gap.start} to ${gap.end}`
                : "All years"}{" "}
              ·{" "}
              {gap.source === "iu_crime_log"
                ? "IU crime log"
                : "BPD calls for service"}
            </div>
            <p className="text-caption text-muted-foreground">{gap.reason}</p>
          </li>
        ))}
      </ul>
      {coverage.geocoding.length > 0 && (
        <div>
          <div className="mb-2 flex justify-between text-caption text-muted-foreground">
            <span>
              IU crime log incidents placed on the map (sensitive ones never)
            </span>
            <span>teal = placed</span>
          </div>
          <ul className="flex flex-col gap-2 text-caption">
            {coverage.geocoding.map((g) => {
              const share = g.incidents
                ? Math.round((g.placed / g.incidents) * 100)
                : 0;
              return (
                <li
                  key={g.kind}
                  className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1"
                >
                  <span>{KINDS[g.kind]}</span>
                  <span className="tabular-nums text-muted-foreground">
                    {g.placed.toLocaleString()} of{" "}
                    {g.incidents.toLocaleString()} ({share}%)
                  </span>
                  <div className="col-span-2 h-1.5 overflow-hidden rounded-full bg-muted">
                    <div
                      className="h-full"
                      style={{
                        width: `${share}%`,
                        background: color(tokens.activity.quiet, dark),
                      }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <div>
        <div className="mb-1 text-caption text-muted-foreground">
          BPD calls for service per year (district only, no street address)
        </div>
        <div className="flex h-16 items-end gap-1">
          {coverage.bpd_calls_per_year.map((y) => (
            <div
              key={y.year}
              className="flex flex-1 flex-col items-center gap-1"
            >
              <div
                className="w-full rounded-t"
                style={{
                  height: `${(y.calls / most) * 48}px`,
                  background: color(tokens.activity.quiet, dark),
                }}
                title={`${y.year}: ${y.calls.toLocaleString()} calls`}
              />
              <span className="text-[10px] text-muted-foreground">
                {String(y.year).slice(2)}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

interface TonightScores {
  deviance: number;
  mae: number;
  rows: number;
}

interface TonightModel {
  method: "model" | "rule" | null;
  model?: string | null;
  scores?: {
    model: TonightScores | null;
    rule: TonightScores;
    last_week: TonightScores;
  };
  trained_at?: string;
  run_id?: string;
}

interface Watcher {
  enabled: boolean;
  last_checked?: string | null;
  last_status?: number | null;
  last_changed?: string | null;
  last_error?: string | null;
  next_briefing: { event: string; at: string } | null;
  next_digest: string;
}

const when = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString() : "not yet";

function WatcherCard({ watcher }: { watcher: Watcher | null }) {
  if (!watcher) return null;
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-body">
      <dt className="text-muted-foreground">IU alert page</dt>
      <dd>
        {watcher.enabled
          ? watcher.last_error
            ? `Last check failed (${watcher.last_error})`
            : "Watching"
          : "Off in this demo"}
      </dd>
      {watcher.enabled && (
        <>
          <dt className="text-muted-foreground">Last checked</dt>
          <dd className="tabular-nums">{when(watcher.last_checked)}</dd>
          <dt className="text-muted-foreground">Last new alert</dt>
          <dd className="tabular-nums">{when(watcher.last_changed)}</dd>
        </>
      )}
      <dt className="text-muted-foreground">Next briefing</dt>
      <dd>
        {watcher.next_briefing
          ? `${watcher.next_briefing.event}, ${when(watcher.next_briefing.at)}`
          : "No event night ahead"}
      </dd>
      <dt className="text-muted-foreground">Next digest</dt>
      <dd className="tabular-nums">{when(watcher.next_digest)}</dd>
    </dl>
  );
}

function TonightModelCard({ card }: { card: TonightModel | null }) {
  if (!card)
    return (
      <p className="text-body text-muted-foreground">
        Loading the tonight forecast…
      </p>
    );
  if (!card.method || !card.scores) {
    return (
      <p className="text-body text-muted-foreground">
        No tonight forecast imported yet.
      </p>
    );
  }
  const rows: [string, TonightScores | null][] = [
    [`Trained model${card.model ? ` (${card.model})` : ""}`, card.scores.model],
    ["Simple rule (4-week mean, event nights)", card.scores.rule],
    ["Same night last week", card.scores.last_week],
  ];
  return (
    <div className="flex flex-col gap-3 text-body">
      <p>
        In use:{" "}
        <strong>
          {card.method === "model" ? "the trained model" : "the simple rule"}
        </strong>
        {card.method === "rule" &&
          (card.scores.model
            ? " (the model did not beat it on 2025-2026)"
            : " (no model trained yet)")}
      </p>
      <table className="w-full text-left text-caption tabular-nums">
        <thead className="text-muted-foreground">
          <tr>
            <th className="font-normal">Method</th>
            <th className="font-normal">Test deviance (lower is better)</th>
            <th className="font-normal">Mean error</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, score]) => (
            <tr key={label}>
              <td>{label}</td>
              <td>{score ? score.deviance.toFixed(3) : "not trained"}</td>
              <td>{score ? score.mae.toFixed(3) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="text-caption text-muted-foreground">
        From city calls for service per police zone; calls are not crimes. Made{" "}
        {card.trained_at ? new Date(card.trained_at).toLocaleDateString() : "—"}{" "}
        (run {card.run_id}).
      </p>
    </div>
  );
}

export function ConsoleView({ session }: { session: Session }) {
  const dark = useDark();
  const token = session.token;
  const [rows, setRows] = useState<LatencyRow[]>([]);
  const [replays, setReplays] = useState<Replay[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [coverage, setCoverage] = useState<Coverage | null>(null);
  const [tonightModel, setTonightModel] = useState<TonightModel | null>(null);
  const [watcher, setWatcher] = useState<Watcher | null>(null);
  const [clock, setClock] = useState<Clock | null>(null);
  const [sent, setSent] = useState<string | null>(null);
  const title = useCampus().console_title;

  const refresh = useCallback(() => {
    if (token) api<LatencyRow[]>("/api/latency", token).then(setRows);
  }, [token]);

  useEffect(() => {
    if (!token) return;
    let live = true;
    Promise.all([
      api<LatencyRow[]>("/api/latency", token),
      api<Replay[]>("/api/replays", token),
      api<Coverage>("/api/coverage", token),
      api<Clock>("/api/clock", token),
      api<TonightModel>("/api/tonight-model", token),
      api<Watcher>("/api/watcher", token),
    ]).then(
      ([latency, list, data, current, model, watching]) => {
        if (!live) return;
        setRows(latency);
        setReplays(list);
        setCoverage(data);
        setClock(current);
        setTonightModel(model);
        setWatcher(watching);
        setLoaded(true);
      },
      () => live && setLoaded(true),
    );
    return () => {
      live = false;
    };
  }, [token]);

  const { connected } = useSocket(token, (message) => {
    if (message.type === "latency" || message.type === "alert") refresh();
    if (message.type === "clock") setClock(message.clock);
  });

  const post = (path: string, body: object, label: string) => {
    if (!token) return;
    api(path, token, { method: "POST", body: JSON.stringify(body) }).then(() =>
      setSent(label),
    );
  };

  return (
    <div className="min-h-screen px-5 py-4">
      <header className="mb-4 flex flex-wrap items-center gap-3">
        <span className="grid size-10 place-items-center rounded-card bg-primary text-primary-foreground">
          <ShieldCheck className="size-5" aria-hidden />
        </span>
        <div className="mr-auto">
          <h1 className="text-title font-semibold tracking-[-0.01em]">
            {title}
          </h1>
          <p className="text-caption text-muted-foreground">
            Drills and replays reach test accounts only. Every message says
            DRILL or RECONSTRUCTION.
          </p>
        </div>
        <Badge variant={connected ? "default" : "outline"}>
          {connected ? "Connected" : "Connecting…"}
        </Badge>
      </header>
      <ConsoleTabs
        token={token}
        dark={dark}
        overview={
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle>Drill</CardTitle>
                <CardDescription>
                  &quot;DRILL: Shelter in place, avoid Kirkwood Avenue.&quot;
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                <Button
                  onClick={() =>
                    post("/api/drill", { action: "drill" }, "Drill sent")
                  }
                >
                  <Megaphone /> Send drill
                </Button>
                <Button
                  variant="outline"
                  onClick={() =>
                    post(
                      "/api/drill",
                      { action: "all_clear" },
                      "All-clear sent",
                    )
                  }
                >
                  <ShieldCheck /> Send all-clear
                </Button>
                {sent && (
                  <p className="w-full text-caption text-muted-foreground">
                    {sent}
                  </p>
                )}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Demo clock</CardTitle>
                <CardDescription>
                  {clock
                    ? `${clock.live ? "Live" : "Moved"}: ${new Date(clock.now).toLocaleString()}`
                    : "…"}
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    post("/api/clock", { preset: "live" }, "Clock: live")
                  }
                >
                  <Sun /> Live
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    post(
                      "/api/clock",
                      { preset: "late_night" },
                      "Clock: late night",
                    )
                  }
                >
                  <MoonStar /> Late night, 11:45 pm
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    post(
                      "/api/clock",
                      { preset: "event_night" },
                      "Clock: event night",
                    )
                  }
                >
                  <PartyPopper /> Event night, 11:45 pm
                </Button>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Replays</CardTitle>
                <CardDescription>
                  IU&apos;s real alert texts and times, one minute per second.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                {listState(loaded, replays.length) === "loading" && (
                  <p className="text-body text-muted-foreground">
                    Loading replays…
                  </p>
                )}
                {listState(loaded, replays.length) === "empty" && (
                  <p className="text-body text-muted-foreground">
                    No replays available.
                  </p>
                )}
                {replays.map((replay) => (
                  <div key={replay.id} className="flex items-start gap-3">
                    <History className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
                    <div className="min-w-0 flex-1">
                      <div className="text-body font-medium">
                        {replay.title}
                      </div>
                      <div className="text-caption text-muted-foreground">
                        {new Date(replay.first).toLocaleDateString()} ·{" "}
                        {replay.alerts} IU alerts
                      </div>
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        post(
                          `/api/replays/${replay.id}`,
                          {},
                          `Replaying ${replay.title}`,
                        )
                      }
                    >
                      Replay
                    </Button>
                  </div>
                ))}
              </CardContent>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Clock3 className="size-4" /> Latency board
                </CardTitle>
                <CardDescription>
                  From the official time to the moment each screen showed the
                  alert.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <LatencyBoard rows={rows} dark={dark} loaded={loaded} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Data coverage</CardTitle>
                <CardDescription>
                  What public data covers, and where it is missing.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <CoveragePanel coverage={coverage} dark={dark} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Watcher and schedule</CardTitle>
                <CardDescription>
                  IU&apos;s live alert page, and when briefings and digests go
                  out.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <WatcherCard watcher={watcher} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Tonight model</CardTitle>
                <CardDescription>
                  Which method makes the Tonight map, and how it scored.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <TonightModelCard card={tonightModel} />
              </CardContent>
            </Card>
          </div>
        }
      />
    </div>
  );
}
