import { HeartHandshake, LogOut, MapPin, Settings as SettingsIcon, Shield } from "lucide-react-native";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View, useColorScheme } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ActivityMap } from "../components/ActivityMap";
import { LayerSwitch } from "../components/LayerSwitch";
import { BusyLegend } from "../components/BusyLayer";
import { WeatherLegend } from "../components/WeatherLayer";
import { warningLines } from "../mapLayers";
import type { LayerLoad, MapLayer } from "../mapLayers";
import { AlertPopup, shownAlerts } from "../components/AlertPopup";
import { popupFor } from "../popup";
import { prefsFrom } from "../notificationChoices";
import { EmergencyContacts } from "../components/EmergencyContacts";
import { ErrorState } from "../components/states/ErrorState";
import { EmptyState } from "../components/states/EmptyState";
import { SkeletonMap, SkeletonRows } from "../components/states/Skeleton";
import { viewState, type LoadPhase } from "../viewState";
import { WhatToDoButton, WhatToDoSheet } from "../components/WhatToDo";
import { AlertBanner, ThreadCard } from "../components/AlertCard";
import { AreaCheck } from "../components/AreaCheck";
import { toneColors } from "../alertTone";
import { LiveFeed } from "../components/LiveFeed";
import { Survey } from "../components/Survey";
import { CheckInCard, type Reassure } from "../components/CheckInCard";
import { Inbox, type MailboxMessage } from "../components/Inbox";
import { api, apiSend, useSocket, type Session, useCampus } from "../client";
import {
  commentThread,
  checkInText,
  clockTime,
  hasTonight,
  threadsOf,
  type Alert,
  type CheckIn,
  type Clock,
  type IncidentPoints,
  type BusyNow,
  type OpenWarning,
  campusTime,
  type Segments,
  type Student,
  type TimeWindow,
} from "../shared/api";
import { ui } from "../components/ui";
import tokens from "../shared/tokens.json";
import { Card } from "../components/ui/Card";
import { OfflineBanner } from "../components/OfflineBanner";
import { Button } from "../components/ui/Button";
import { brandColor } from "../campus";
import { splitThreads } from "../homeOrder";

const CHIPS: Record<TimeWindow, string> = { late_night: "Late nights", event_night: "Event nights", tonight: "Tonight" };

function sharingText(s: Student): string {
  if (s.sharing === "on") {
    return s.location ? `Sharing live location · updated ${clockTime(s.location.at)}` : "Sharing on · waiting for a location";
  }
  return s.sharing === "paused" ? "Sharing paused" : "Not sharing right now";
}

// The parent's home: only the students this parent is linked to (the student accepted the link).
// The location shows only while this screen is open and is never stored. No switching between parents.
export function ParentHome({
  session,
  onLeave,
  onEnded,
  onSettings,
}: {
  session: Session;
  onLeave: () => void;
  onEnded?: () => void; // the server no longer knows this sign-in (client.ts useSocket)
  onSettings: () => void;
}) {
  const campus = useCampus();
  const [guide, setGuide] = useState(false);
  const dark = useColorScheme() === "dark";
  const tone = dark ? "dark" : "light";
  const muted = dark ? "#c9bba9" : "#5c4f4a";
  const primary = brandColor(campus.theme, dark);
  const token = session.token;
  const [students, setStudents] = useState<Student[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [checkIns, setCheckIns] = useState<CheckIn[]>([]);
  const [banner, setBanner] = useState<Alert | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [phase, setPhase] = useState<LoadPhase>("loading");
  const [attempt, setAttempt] = useState(0);
  const [segments, setSegments] = useState<Segments | null>(null);
  const [points, setPoints] = useState<IncidentPoints | null>(null);
  const [mail, setMail] = useState<MailboxMessage[]>([]);
  const [clock, setClock] = useState<Clock | null>(null);
  const [chosen, setChosen] = useState<TimeWindow | null>(null);
  const [layer, setLayer] = useState<MapLayer>("activity");
  const [focus, setFocus] = useState<{ id: string; at: number } | null>(null); // one warning on the map
  const [busy, setBusy] = useState<BusyNow | null>(null);
  const [busyLoad, setBusyLoad] = useState<LayerLoad>("loading");
  const kept = (load: LayerLoad): LayerLoad => (load === "ok" ? "ok" : "error"); // a failed refresh keeps the last list
  useEffect(() => {
    if (layer === "busy")
      api<BusyNow>("/api/busy", token).then(
        (b) => (setBusy(b), setBusyLoad("ok")),
        () => setBusyLoad(kept),
      );
  }, [layer, token]);
  // Weather: warnings in force with their areas, refreshed when an alert arrives.
  const [warnings, setWarnings] = useState<OpenWarning[]>([]);
  const [weatherLoad, setWeatherLoad] = useState<LayerLoad>("loading");
  useEffect(() => {
    if (layer === "weather")
      api<{ warnings: OpenWarning[] }>("/api/weather/open", token).then(
        (r) => (setWarnings(r.warnings), setWeatherLoad("ok")),
        () => setWeatherLoad(kept),
      );
  }, [layer, token, alerts.length]);
  const weather = warningLines(warnings, (iso) => campusTime(iso, campus.timezone), Date.now());
  // The live alert pop-up: on a new live alert, and on opening the app during one (once per message).
  const [popupId, setPopupId] = useState<string | null>(null);
  const [showNotes, setShowNotes] = useState(true); // Settings → Notifications → notes
  useEffect(() => {
    if (popupId) api<unknown>("/api/notification-prefs", token).then((f) => setShowNotes(prefsFrom(f).notes), () => {});
  }, [popupId, token]);
  useEffect(() => {
    if (popupId) return;
    const next = popupFor(threadsOf(alerts, Date.now()), shownAlerts);
    if (next) {
      shownAlerts.add(next.latest.id);
      setPopupId(next.id);
    }
  }, [alerts, popupId]);
  const [notesVersion, setNotesVersion] = useState<Record<string, number>>({});
  const [commentsVersion, setCommentsVersion] = useState<Record<string, number>>({});
  const [reassure, setReassure] = useState<Record<string, Reassure>>({});
  const patch = (id: string, change: Partial<Reassure>) =>
    setReassure((all) => ({ ...all, [id]: { ...all[id], ...change } }));
  const ask = (id: string, kind: "check-in" | "are-you-ok") => {
    patch(id, kind === "check-in" ? { band: { state: "pending" } } : { ok: "pending" });
    const failed = () => patch(id, kind === "check-in" ? { band: { state: "unreachable" } } : { ok: undefined });
    apiSend(`/api/${kind}/${id}`, token, "POST").then((r) => r.ok || failed(), failed);
  };
  const now = Date.now();

  useEffect(() => {
    let live = true;
    const quiet = () => {};
    setPhase((p) => (p === "done" ? p : "loading"));
    Promise.all([api<Alert[]>("/api/alerts", token), api<Segments>("/api/segments", token)]).then(
      ([a, m]) => {
        if (!live) return;
        setAlerts(a);
        setSegments(m);
        setClock(m.clock);
        setPhase("done");
      },
      () => live && setPhase((p) => (p === "done" ? p : "error")),
    );
    api<IncidentPoints>("/api/incidents?days=90", token).then((p) => live && setPoints(p), quiet);
    api<MailboxMessage[]>("/api/mailbox", token).then((m) => live && setMail(m), quiet);
    return () => {
      live = false;
    };
  }, [token, attempt]);

  const nameOf = (id: string) => students.find((s) => s.id === id)?.name ?? "Your student";
  const { send, connected, status } = useSocket(token, (message) => {
    switch (message.type) {
      case "busy":
        setBusy({ blocks: message.blocks, areas: message.areas, updated: message.updated });
        setBusyLoad("ok");
        break;
      case "hello":
        setStudents(message.students ?? []);
        setCheckIns(message.check_ins ?? []);
        setClock(message.clock);
        break;
      case "check_in":
        setCheckIns((list) => [
          ...list.filter((c) => !(c.thread_id === message.check_in.thread_id && c.student_id === message.check_in.student_id)),
          message.check_in,
        ]);
        break;
      case "check_in_cleared":
        setCheckIns((list) => list.filter((c) => c.thread_id !== message.thread_id));
        break;
      case "alert":
        setAlerts((list) => [message.alert, ...list]);
        setBanner(message.alert);
        send({ type: "ack", alert_id: message.alert.id, client: "ios" });
        break;
      case "location":
        setStudents((list) =>
          list.map((s) => (s.id === message.student_id ? { ...s, location: { lat: message.lat, lon: message.lon, at: message.at } } : s)),
        );
        break;
      case "sharing":
        setStudents((list) =>
          list.map((s) =>
            s.id === message.student_id ? { ...s, sharing: message.state, location: message.state === "on" ? s.location : null } : s,
          ),
        );
        if (message.state === "paused") setNotice(`${nameOf(message.student_id)}: Sharing paused.`);
        break;
      case "heads_up":
        setNotice(`Heads-up: ${message.student_name} is on ${message.segment_name}, which is busier at this time of night.`);
        break;
      case "clock":
        setClock(message.clock);
        break;
      case "notes_changed":
        setNotesVersion((v) => ({ ...v, [message.thread_id]: (v[message.thread_id] ?? 0) + 1 }));
        break;
      case "comment":
      case "comment_hidden":
      case "comments_closed": {
        const thread = commentThread(message);
        if (thread) setCommentsVersion((v) => ({ ...v, [thread]: (v[thread] ?? 0) + 1 }));
        break;
      }
      case "band_result":
        patch(message.student_id, {
          band: { state: message.state, band: message.band, answered_at: message.answered_at },
        });
        break;
      case "ok_result":
        patch(message.student_id, { ok: message.state });
        break;
      case "arrived_home":
        patch(message.student_id, { arrivedAt: message.at });
        setNotice(`${message.student_name} arrived home.`);
        break;
    }
  }, onEnded);

  const withTonight = hasTonight(segments);
  const picked = chosen === "tonight" && !withTonight ? null : chosen;
  const window: TimeWindow =
    picked ?? (clock?.windows.includes("event_night") ? "event_night" : (clock?.windows[0] ?? "late_night"));
  const threads = threadsOf(alerts, now);
  const { live, past } = splitThreads(threads);
  const mapView = viewState({ loading: phase === "loading", error: phase === "error", empty: false });
  const listView = viewState({ loading: phase === "loading", error: phase === "error", empty: past.length === 0 });
  const popupThread = threads.find((t) => t.id === popupId) ?? null;

  return (
    <SafeAreaView className="flex-1 bg-background dark:bg-background-dark" edges={["top"]}>
      <View className="flex-row items-center px-4 pb-2 pt-1">
        <Shield size={22} color={primary} />
        <View className="ml-2 flex-1">
          <Text className={ui.title}>{session.account.name}</Text>
          <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
            {connected ? "Connected · parent" : "Connecting…"}
          </Text>
        </View>
        <View className="flex-row">
          <Pressable accessibilityRole="button" accessibilityLabel="Settings" onPress={onSettings} className="min-h-11 min-w-11 items-center justify-center">
            <SettingsIcon size={18} color={muted} />
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel="Sign out" onPress={onLeave} className="min-h-11 min-w-11 items-center justify-center">
            <LogOut size={18} color={muted} />
          </Pressable>
        </View>
      </View>
      <OfflineBanner status={status} dark={dark} />
      {banner && <AlertBanner alert={banner} dark={dark} onClose={() => setBanner(null)} />}
      <AlertPopup
        thread={popupThread}
        dark={dark}
        features={segments?.features}
        onClose={() => {
          if (popupThread) shownAlerts.add(popupThread.latest.id); // an update seen here stays seen
          setPopupId(null);
        }}
        notes={
          popupThread && showNotes && (
            <LiveFeed
              token={token}
              threadId={popupThread.id}
              notesVersion={(notesVersion[popupThread.id] ?? 0) + (notesVersion["*"] ?? 0)}
              commentsVersion={commentsVersion[popupThread.id] ?? 0}
              muted={muted}
              accent={toneColors(tokens.alert[popupThread.tone], dark).accent}
            />
          )
        }
      />
      <ScrollView contentContainerClassName="px-4 pb-10">
        {notice && (
          <Pressable accessibilityRole="button" onPress={() => setNotice(null)} className="mb-3 rounded-xl p-4" style={{ backgroundColor: dark ? tokens.warm.softDark : tokens.warm.softLight }}>
            <Text style={{ color: dark ? tokens.warm.dark : tokens.warm.light }}>{notice}</Text>
          </Pressable>
        )}
        {live.length > 0 && (
          <>
            <Text accessibilityRole="header" className={ui.section}>
              Live now
            </Text>
            {live.map((thread) => (
              <ThreadCard key={thread.id} thread={thread} dark={dark} features={segments?.features}>
                {checkIns
                  .filter((c) => c.thread_id === thread.id)
                  .map((c) => (
                    <Text key={c.student_id} className="mt-2 font-medium text-foreground dark:text-foreground-dark">
                      {c.student_name}: {checkInText(c)}
                    </Text>
                  ))}
                <LiveFeed
                  token={token}
                  threadId={thread.id}
                  notesVersion={(notesVersion[thread.id] ?? 0) + (notesVersion["*"] ?? 0)}
                  commentsVersion={commentsVersion[thread.id] ?? 0}
                  muted={dark ? "#c9bba9" : "#5c4f4a"}
                  accent={toneColors(tokens.alert[thread.tone], dark).accent}
                />
              </ThreadCard>
              ))}
          </>
        )}
        <Text accessibilityRole="header" className={ui.section}>
          Your family
        </Text>
        {students.length === 0 ? (
          <Card variant="calm" className="mt-3" title="No student linked yet">
            <Text className="mb-3 text-sm text-muted-foreground dark:text-muted-foreground-dark">
              Invite your student from Settings. They decide whether to accept.
            </Text>
            <Button title="Invite your student" variant="secondary" onPress={onSettings} />
          </Card>
        ) : (
          students.map((s) => (
            <Card key={s.id} dark={dark} className="mt-3">
              <View className="flex-row items-center gap-2">
                <HeartHandshake size={18} color={muted} />
                <Text className="font-semibold text-foreground dark:text-foreground-dark">{s.name}</Text>
              </View>
              <View className="mt-1 flex-row items-center gap-1">
                {s.sharing === "on" && <MapPin size={14} color={tokens.student[tone]} />}
                <Text className="text-sm text-muted-foreground dark:text-muted-foreground-dark">{sharingText(s)}</Text>
              </View>
              <Text className="mt-2 text-xs text-muted-foreground dark:text-muted-foreground-dark">
                {s.name} chooses when to share and can pause anytime. You see it only while this screen is open; it is never saved.
              </Text>
              <CheckInCard
                name={s.name}
                state={reassure[s.id] ?? {}}
                muted={muted}
                onCheckIn={() => ask(s.id, "check-in")}
                onAreYouOk={() => ask(s.id, "are-you-ok")}
              />
            </Card>
          ))
        )}
        <Text accessibilityRole="header" className={ui.section}>
          Around campus
        </Text>
        <LayerSwitch layer={layer} onChange={setLayer} />
        {mapView === "loading" ? (
          <SkeletonMap />
        ) : mapView === "error" ? (
          <View className="mt-3">
            <ErrorState message="Could not load the map and alerts. Check your connection and try again." onRetry={() => setAttempt((n) => n + 1)} />
          </View>
        ) : (
          <View className="mt-3 h-80 overflow-hidden rounded-card">
            <ActivityMap segments={segments} window={window} dark={dark} onSelect={() => {}} points={points} students={students} layer={layer} busy={busy} weather={weather} focus={focus} />
          </View>
        )}
        {layer === "busy" && mapView !== "loading" && mapView !== "error" && <BusyLegend busy={busy} load={busyLoad} dark={dark} />}
        {layer === "weather" && mapView !== "loading" && mapView !== "error" && <WeatherLegend lines={weather} load={weatherLoad} dark={dark} onFocus={(id) => setFocus({ id, at: Date.now() })} />}
        {layer === "activity" && (
          <View className="mt-2 flex-row self-start rounded-full bg-muted p-1 dark:bg-muted-dark">
            {(["late_night", "event_night", ...(withTonight ? (["tonight"] as const) : [])] as const).map((w) => (
              <Pressable
                key={w}
                accessibilityRole="button"
                accessibilityState={{ selected: w === window }}
                onPress={() => setChosen(w)}
                className={`min-h-11 justify-center rounded-full px-4 ${w === window ? "bg-card dark:bg-card-dark" : ""}`}
              >
                <Text className="text-sm text-foreground dark:text-foreground-dark">{CHIPS[w]}</Text>
              </Pressable>
            ))}
          </View>
        )}
        <AreaCheck token={token} window={window} />
        <Text accessibilityRole="header" className={ui.section}>
          Get help
        </Text>
        <EmergencyContacts dark={dark} />
        <WhatToDoButton dark={dark} onPress={() => setGuide(true)} />
        <WhatToDoSheet visible={guide} dark={dark} onClose={() => setGuide(false)} />
        <Inbox messages={mail} muted={muted} />
        <Text accessibilityRole="header" className={ui.section}>
          Earlier alerts
        </Text>
        {listView === "loading" ? (
          <SkeletonRows />
        ) : listView === "error" ? (
          <ErrorState message="Could not load alerts. Check your connection and try again." onRetry={() => setAttempt((n) => n + 1)} />
        ) : listView === "empty" ? (
          <EmptyState
            message={live.length > 0 ? "No earlier alerts." : `No alerts. Official ${campus.institution} alerts appear here the moment they are sent.`}
          />
        ) : (
          past.map((thread) => (
            <ThreadCard key={thread.id} thread={thread} dark={dark} features={segments?.features}>
              {checkIns
                .filter((c) => c.thread_id === thread.id)
                .map((c) => (
                  <Text key={c.student_id} className="mt-2 font-medium text-foreground dark:text-foreground-dark">
                    {c.student_name}: {checkInText(c)}
                  </Text>
                ))}
              <LiveFeed
                token={token}
                threadId={thread.id}
                notesVersion={(notesVersion[thread.id] ?? 0) + (notesVersion["*"] ?? 0)}
                commentsVersion={commentsVersion[thread.id] ?? 0}
                muted={dark ? "#c9bba9" : "#5c4f4a"}
                accent={toneColors(tokens.alert[thread.tone], dark).accent}
              />
            </ThreadCard>
          ))
        )}
        <Survey token={token} />
      </ScrollView>
    </SafeAreaView>
  );
}
