import * as Location from "expo-location";
import { homeFor } from "../campus";
import * as Notifications from "expo-notifications";
import { House, LogOut, MapPin, PauseCircle, Settings as SettingsIcon, Shield } from "lucide-react-native";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Pressable, ScrollView, Text, View, useColorScheme } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ActivityMap } from "../components/ActivityMap";
import { LayerSwitch } from "../components/LayerSwitch";
import { BusyLegend } from "../components/BusyLayer";
import { CrowdReportButton } from "../components/CrowdReportButton";
import { canReport } from "../crowdReport";
import { WeatherLegend } from "../components/WeatherLayer";
import { warningLines } from "../mapLayers";
import type { LayerLoad, MapLayer } from "../mapLayers";
import { AlertPopup, shownAlerts } from "../components/AlertPopup";
import { popupFor } from "../popup";
import { prefsFrom } from "../notificationChoices";
import { EmergencyContacts } from "../components/EmergencyContacts";
import { WhatToDoButton, WhatToDoSheet } from "../components/WhatToDo";
import { AlertBanner, CheckInControls, ThreadCard } from "../components/AlertCard";
import { CheckingInBadge } from "../components/CheckingInBadge";
import { AreaCheck } from "../components/AreaCheck";
import { toneColors } from "../alertTone";
import { LiveFeed } from "../components/LiveFeed";
import { Survey } from "../components/Survey";
import { Inbox, type MailboxMessage } from "../components/Inbox";
import { Scoreboard } from "../components/Scoreboard";
import { ErrorState } from "../components/states/ErrorState";
import { EmptyState } from "../components/states/EmptyState";
import { SkeletonMap, SkeletonRows } from "../components/states/Skeleton";
import { loadOf } from "../scoreboard";
import { viewState, type LoadPhase } from "../viewState";
import { brandColor } from "../campus";
import { api, useCampus, useSocket, type Session } from "../client";
import { homeArea, reassurance, signingKey } from "../home";
import { AreYouOk } from "../components/AreYouOk";
import { ConsentSheet } from "../components/ConsentSheet";
import { askBusyConsent, checkInDue } from "../busyNow";
import { consentsApi, type ConsentKind, type ConsentState } from "../consents";
import { answerBand } from "../signing";
import { BackgroundSession } from "../components/BackgroundSession";
import { pressed, ui } from "../components/ui";
import { notifyAreYouOk, onAreYouOkAnswer, registerAreYouOk } from "../notifications";
import { HOME, HOME_RADIUS_M, distance, highSegmentHere, type LatLon } from "../geo";
import {
  commentThread,
  activeWindows,
  hasTonight,
  levelFor,
  reachedHomeOnEventNight,
  tonightMethod,
  threadsOf,
  tonightOf,
  toneOf,
  type Alert,
  type Area,
  type CheckIn,
  type ClientMessage,
  type Clock,
  type IncidentPoints,
  type ParentRequest,
  type SegmentFeature,
  type BusyNow,
  type OpenWarning,
  campusTime,
  type Segments,
  type Sharing,
  type TimeWindow,
} from "../shared/api";
import tokens from "../shared/tokens.json";
import { Card } from "../components/ui/Card";
import { OfflineBanner } from "../components/OfflineBanner";
import { splitThreads } from "../homeOrder";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: false,
    shouldSetBadge: false,
  }),
});

function notify(title: string, body: string) {
  Notifications.scheduleNotificationAsync({ content: { title, body }, trigger: null }).catch(() => {});
}

function Chip({ label, active, onPress }: { label: string; active: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button"
      onPress={onPress}
      className={`min-h-11 justify-center rounded-full px-4 ${active ? "bg-card dark:bg-card-dark" : ""}`}
    >
      <Text className="text-xs text-foreground dark:text-foreground-dark">{label}</Text>
    </Pressable>
  );
}

export function StudentHome({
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
  const dark = useColorScheme() === "dark";
  const token = session.token;
  const campus = useCampus();
  const [guide, setGuide] = useState(false);
  const campusNow = useRef(campus); // read by the long-lived location watcher
  campusNow.current = campus;
  const [viewers, setViewers] = useState<string[]>([]);
  const [okRequest, setOkRequest] = useState<ParentRequest | null>(null);
  // "Are you OK?", live or still waiting when this screen connects (back from Settings, say):
  // the card shows the newest; with the feature off, each is answered "off".
  const okAsked = (requests: ParentRequest[], reply: (message: ClientMessage) => void, alert: boolean) => {
    reassurance.get().then((settings) => {
      if (!settings.areYouOk) {
        for (const r of requests) reply({ type: "ok_answer", request_id: r.request_id, answer: "off" });
        return;
      }
      const newest = requests[requests.length - 1];
      if (!newest) return;
      setOkRequest(newest);
      if (alert) notifyAreYouOk(newest.from, newest.request_id);
    });
  };
  // Consents (Sprint 11): asked the first time each feature is used; location waits for a yes.
  const [consent, setConsent] = useState<Partial<Record<ConsentKind, ConsentState>>>({});
  const [asking, setAsking] = useState<{ kind: ConsentKind; then?: () => void } | null>(null);
  useEffect(() => {
    consentsApi.list(token).then((found) => {
      const states = Object.fromEntries(found.map((c) => [c.kind, c.state]));
      setConsent(states);
      if (states.location_precise === "not_asked") setAsking({ kind: "location_precise" });
    }, () => {});
  }, [token]);
  const choose = async (granted: boolean) => {
    const current = asking;
    setAsking(null);
    if (!current) return;
    await consentsApi.choose(token, current.kind, granted).catch(() => null);
    setConsent((c) => ({ ...c, [current.kind]: granted ? "granted" : "declined" }));
    if (granted) current.then?.();
  };
  const locationOk = consent.location_precise === "granted";
  // Opening Busy now asks once whether to help count (looking never needs a yes).
  const pickLayer = (next: MapLayer) => {
    setLayer(next);
    if (askBusyConsent("student", consent.busy_now ?? "unknown", next)) setAsking({ kind: "busy_now" });
  };
  const [sharing, setSharing] = useState<Sharing>("off");
  const [untilHome, setUntilHome] = useState(false);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [checkIns, setCheckIns] = useState<CheckIn[]>([]);
  const [banner, setBanner] = useState<Alert | null>(null);
  const [clock, setClock] = useState<Clock | null>(null);
  const [segments, setSegments] = useState<Segments | null>(null);
  const [points, setPoints] = useState<IncidentPoints | null>(null);
  const [mail, setMail] = useState<MailboxMessage[]>([]);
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
  const [notesVersion, setNotesVersion] = useState<Record<string, number>>({});
  const [commentsVersion, setCommentsVersion] = useState<Record<string, number>>({});
  const [selected, setSelected] = useState<SegmentFeature | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [phase, setPhase] = useState<LoadPhase>("loading");
  const [attempt, setAttempt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const weather = warningLines(warnings, (iso) => campusTime(iso, campus.timezone), now);
  const here = useRef<LatLon | null>(null);

  // "Minutes ago" figures refresh every 30 s.
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  const lastHeadsUp = useRef<string | null>(null);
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

  useEffect(() => {
    let live = true;
    setPhase((p) => (p === "done" ? p : "loading"));
    Promise.all([api<Segments>("/api/segments", token), api<Alert[]>("/api/alerts", token)]).then(
      ([map, history]) => {
        if (!live) return;
        setSegments(map);
        setClock(map.clock);
        setAlerts(history);
        setPhase("done");
      },
      () => live && setPhase((p) => (p === "done" ? p : "error")),
    );
    api<MailboxMessage[]>("/api/mailbox", token).then(
      (found) => live && setMail(found),
      () => {},
    );
    api<IncidentPoints>("/api/incidents?days=90", token).then(
      (found) => live && setPoints(found),
      () => {},
    );
    Notifications.requestPermissionsAsync().catch(() => {});
    return () => {
      live = false;
    };
  }, [token, attempt]);

  const { send, connected, status } = useSocket(token, (message, reply) => {
    switch (message.type) {
      case "busy":
        setBusy({ blocks: message.blocks, areas: message.areas, updated: message.updated });
        setBusyLoad("ok");
        break;
      case "hello": {
        setViewers(message.viewers ?? []);
        setSharing(message.sharing ?? "off");
        setCheckIns(message.check_ins ?? []);
        setClock(message.clock);
        if (message.signing) signingKey.set(message.signing);
        else signingKey.get().then((key) => key || reply({ type: "key_request" }));
        const waiting = message.ok_requests ?? [];
        // A card the server no longer holds (answered from a notification, or forgotten) goes.
        setOkRequest((card) => (card && waiting.some((r) => r.request_id === card.request_id) ? card : null));
        okAsked(waiting, reply, false); // the app is open: the card, no second notification
        for (const r of message.band_requests ?? []) answerBand(r.request_id).then(reply);
        break;
      }
      case "signing":
        signingKey.set({ key_id: message.key_id, secret: message.secret });
        break;
      case "consent_needed":
        setAsking({ kind: message.kind as ConsentKind });
        break;
      case "band_request":
        answerBand(message.request_id).then(reply);
        break;
      case "ok_request":
        okAsked([{ request_id: message.request_id, from: message.from }], reply, true);
        break;
      case "check_in": {
        const latest = message.check_in;
        setCheckIns((list) => [...list.filter((c) => c.thread_id !== latest.thread_id), latest]);
        break;
      }
      case "check_in_cleared":
        setCheckIns((list) => list.filter((c) => c.thread_id !== message.thread_id));
        break;
      case "viewers":
        setViewers(message.labels);
        break;
      case "alert":
        setAlerts((list) => [message.alert, ...list]);
        setBanner(message.alert);
        notify(tokens.alert[toneOf(message.alert)].label, message.alert.text);
        requestAnimationFrame(() => reply({ type: "ack", alert_id: message.alert.id, client: "ios" }));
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
    }
  }, onEnded);

  // Notification buttons answer "Are you OK?" without opening the app.
  useEffect(() => {
    registerAreYouOk();
    return onAreYouOkAnswer((requestId, answer) => {
      send({ type: "ok_answer", request_id: requestId, answer });
      setOkRequest((current) => (current?.request_id === requestId ? null : current));
    });
  }, [send]);

  const changeSharing = useCallback(
    (state: Sharing, home = false) => {
      setSharing(state);
      setUntilHome(state === "on" && home);
      send({ type: "sharing", state });
    },
    [send],
  );

  const share = (home: boolean) => {
    const start = () => changeSharing("on", home);
    if (consent.sharing === "granted") start();
    else setAsking({ kind: "sharing", then: start });
  };

  // The location loop reads the newest state through a ref, so it never restarts.
  // Home area and the student's "Arrived home" switch, read from this phone's secure store.
  const mine = useRef<{ home: Area | null; arrivedHome: boolean; sent: boolean }>({
    home: null,
    arrivedHome: false,
    sent: false,
  });
  useEffect(() => {
    Promise.all([homeArea.get(), reassurance.get()]).then(([home, settings]) => {
      mine.current = { ...mine.current, home, arrivedHome: settings.arrivedHome };
    });
  }, []);

  const latest = useRef({ sharing, untilHome, viewers, segments, clock });
  useEffect(() => {
    latest.current = { sharing, untilHome, viewers, segments, clock };
  });

  // Busy now (v25): while the app is on screen and the student said yes, one check-in every 3
  // minutes. The point goes out once and the server drops it after placing it on a block.
  const busyOk = consent.busy_now === "granted";
  const lastBusy = useRef<number | null>(null);
  useEffect(() => {
    if (!busyOk) {
      lastBusy.current = null;
      return;
    }
    let appState: string = AppState.currentState ?? "unknown";
    let stopped = false;
    const tick = async () => {
      if (!checkInDue(true, appState, lastBusy.current, Date.now())) return;
      lastBusy.current = Date.now();
      let point = here.current;
      if (!point) {
        const permission = await Location.requestForegroundPermissionsAsync().catch(() => null);
        if (!permission?.granted) return;
        const found = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }).catch(() => null);
        point = found ? { lat: found.coords.latitude, lon: found.coords.longitude } : null;
      }
      if (point && !stopped && appState === "active") send({ type: "presence", lat: point.lat, lon: point.lon });
    };
    const watcher = AppState.addEventListener("change", (next) => {
      appState = next;
      if (next === "active") void tick();
    });
    void tick();
    const timer = setInterval(() => void tick(), 15_000);
    return () => {
      stopped = true;
      watcher.remove();
      clearInterval(timer);
    };
  }, [busyOk, send]);

  // A parent just opened their screen while sharing is on: send where we are once.
  useEffect(() => {
    if (sharing === "on" && viewers.length > 0 && here.current) {
      send({ type: "location", ...here.current });
    }
  }, [sharing, viewers, send]);

  useEffect(() => {
    let subscription: Location.LocationSubscription | null = null;
    let stopped = false;
    (async () => {
      if (!locationOk) return; // no location at all before the student says yes
      const permission = await Location.requestForegroundPermissionsAsync();
      if (!permission.granted || stopped) return;
      subscription = await Location.watchPositionAsync(
        { accuracy: Location.Accuracy.High, distanceInterval: 5 },
        ({ coords }) => {
          const point = { lat: coords.latitude, lon: coords.longitude };
          here.current = point;
          const now = latest.current;
          const own = mine.current;
          if (
            now.sharing === "on" &&
            own.arrivedHome &&
            !own.sent &&
            reachedHomeOnEventNight(point, own.home, now.clock?.windows ?? [])
          ) {
            own.sent = true; // the server also sends it once per night
            send({ type: "arrived_home" });
            changeSharing("off"); // tells the server too, even if it already counted this arrival
            setNote("You're home. Sharing ended and your family was told you arrived.");
          } else if (now.sharing === "on" && now.untilHome && distance(point, homeFor(campusNow.current, HOME)) <= HOME_RADIUS_M) {
            changeSharing("off");
            setNote("You're home. Sharing turned off.");
          } else if (now.sharing === "on" && now.viewers.length > 0) {
            send({ type: "location", ...point });
          }
          const windows = activeWindows(now.clock?.windows ?? [], now.segments);
          const hit = highSegmentHere(point, now.segments?.features ?? [], windows);
          if (hit && lastHeadsUp.current !== hit.feature.id) {
            lastHeadsUp.current = hit.feature.id;
            const { reason } = levelFor(hit.feature, hit.window);
            const text = `${hit.feature.properties.name} is busier at this hour. ${reason}.`;
            setNote(`Heads-up: ${text}`);
            notify("Heads-up", text);
            send({ type: "heads_up", segment_id: hit.feature.id });
          } else if (!hit) {
            lastHeadsUp.current = null;
          }
        },
      );
      if (stopped) subscription.remove();
    })();
    return () => {
      stopped = true;
      subscription?.remove();
    };
  }, [changeSharing, send, locationOk]);

  const withTonight = hasTonight(segments);
  const picked = chosen === "tonight" && !withTonight ? null : chosen;
  const window: TimeWindow =
    picked ?? (clock?.windows.includes("event_night") ? "event_night" : (clock?.windows[0] ?? "late_night"));
  const windowLabel = window === "tonight" ? "Tonight" : window === "late_night" ? "Late nights" : "Event nights";
  const threads = threadsOf(alerts, now);
  const { live, past } = splitThreads(threads);
  const mapView = viewState({ loading: phase === "loading", error: phase === "error", empty: false });
  const listView = viewState({ loading: phase === "loading", error: phase === "error", empty: past.length === 0 });
  const popupThread = threads.find((t) => t.id === popupId) ?? null;
  const tonight = tonightOf(segments, window, threads, now);
  const primary = brandColor(campus.theme, dark);
  const muted = dark ? "#c9bba9" : "#5c4f4a";

  return (
    <SafeAreaView className="flex-1 bg-background dark:bg-background-dark" edges={["top"]}>
      <View className="flex-row items-center px-4 pb-2 pt-1">
        <Shield size={22} color={primary} />
        <View className="ml-2 flex-1">
          <Text className={ui.title}>
            Hi {session.account.name}
          </Text>
          <Text className="text-xs text-muted-foreground dark:text-muted-foreground-dark">
            {connected ? "Connected · demo" : "Connecting…"}
          </Text>
        </View>
        <Pressable onPress={onSettings} accessibilityRole="button" accessibilityLabel="Settings" hitSlop={8} className="min-h-11 min-w-11 items-center justify-center">
          <SettingsIcon size={18} color={muted} />
        </Pressable>
        <Pressable onPress={onLeave} accessibilityRole="button" accessibilityLabel="Sign out" hitSlop={8} className="min-h-11 min-w-11 items-center justify-center">
          <LogOut size={18} color={muted} />
        </Pressable>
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
              student={{ live: popupThread.live, closed: popupThread.closed }}
            />
          )
        }
      >
        {popupThread?.live && (
          <CheckInControls
            current={checkIns.find((c) => c.thread_id === popupThread.id) ?? null}
            dark={dark}
            onSend={(state, place) => send({ type: "check_in", thread_id: popupThread.id, state, place })}
          />
        )}
      </AlertPopup>
      <ScrollView contentContainerClassName="px-4 pb-10">
        {live.length > 0 && (
          <>
            <Text accessibilityRole="header" className={ui.section}>
              Live now
            </Text>
            {live.map((thread) => (
                <ThreadCard key={thread.id} thread={thread} dark={dark} features={segments?.features}>
                  {thread.live && (
                    <CheckInControls
                      current={checkIns.find((c) => c.thread_id === thread.id) ?? null}
                      dark={dark}
                      onSend={(state, place) => send({ type: "check_in", thread_id: thread.id, state, place })}
                    />
                  )}
                  <LiveFeed
                    token={token}
                    threadId={thread.id}
                    notesVersion={(notesVersion[thread.id] ?? 0) + (notesVersion["*"] ?? 0)}
                    commentsVersion={commentsVersion[thread.id] ?? 0}
                    muted={dark ? "#c9bba9" : "#5c4f4a"}
                    accent={toneColors(tokens.alert[thread.tone], dark).accent}
                    student={{ live: thread.live, closed: thread.closed }}
                  />
                </ThreadCard>
            ))}
          </>
        )}
        <CheckingInBadge viewers={viewers} dark={dark} onPause={() => changeSharing("paused")} />
        {asking && <ConsentSheet kind={asking.kind} onChoose={choose} />}
        {okRequest && (
          <AreYouOk
            from={okRequest.from}
            onAnswer={(answer) => {
              send({ type: "ok_answer", request_id: okRequest.request_id, answer });
              setOkRequest(null);
            }}
          />
        )}
        <Text accessibilityRole="header" className={ui.section}>
          Around campus
        </Text>
        <Scoreboard tonight={tonight} windowLabel={windowLabel} load={loadOf(phase)} dark={dark} />
        <LayerSwitch layer={layer} onChange={pickLayer} />
        {mapView === "loading" ? (
          <SkeletonMap />
        ) : mapView === "error" ? (
          <View className="mt-3">
            <ErrorState message="Could not load the map and alerts. Check your connection and try again." onRetry={() => setAttempt((n) => n + 1)} />
          </View>
        ) : (
          <View className="mt-3 h-80 overflow-hidden rounded-card">
            <ActivityMap segments={segments} window={window} dark={dark} onSelect={setSelected} points={points} layer={layer} busy={busy} weather={weather} focus={focus} />
          </View>
        )}
        {layer === "busy" && mapView !== "loading" && mapView !== "error" && <BusyLegend busy={busy} load={busyLoad} dark={dark} />}
        {canReport("student", layer, busy?.reports_enabled) && mapView !== "loading" && mapView !== "error" && (
          <CrowdReportButton token={token} connected={connected} dark={dark} />
        )}
        {layer === "weather" && mapView !== "loading" && mapView !== "error" && <WeatherLegend lines={weather} load={weatherLoad} dark={dark} onFocus={(id) => setFocus({ id, at: Date.now() })} />}
        {layer === "activity" && (
          <View className="mt-2 flex-row self-start rounded-full bg-muted p-1 dark:bg-muted-dark">
            <Chip label="Late nights" active={window === "late_night"} onPress={() => setChosen("late_night")} />
            <Chip label="Event nights" active={window === "event_night"} onPress={() => setChosen("event_night")} />
            {withTonight && <Chip label="Tonight" active={window === "tonight"} onPress={() => setChosen("tonight")} />}
          </View>
        )}
        {layer === "activity" && window === "tonight" && (
          <Text className="mt-2 text-xs text-muted-foreground dark:text-muted-foreground-dark">
            Expected from city calls for service (calls are not crimes). Made by: {tonightMethod(segments)}.
          </Text>
        )}
        {selected && layer === "activity" && (
          <Pressable accessibilityRole="button" onPress={() => setSelected(null)} className={ui.card} style={pressed}>
            <Text className="font-semibold text-foreground dark:text-foreground-dark">
              {selected.properties.name}
            </Text>
            <Text className="mt-1 text-sm text-muted-foreground dark:text-muted-foreground-dark">
              {tokens.activity[levelFor(selected, window).level].label}: {levelFor(selected, window).reason}
            </Text>
          </Pressable>
        )}
        {note && (
          <Pressable accessibilityRole="button"
            onPress={() => setNote(null)}
            className="mt-3 rounded-xl p-4"
            style={{ backgroundColor: dark ? tokens.warm.softDark : tokens.warm.softLight }}
          >
            <Text style={{ color: dark ? tokens.warm.dark : tokens.warm.light }}>{note}</Text>
          </Pressable>
        )}
        <AreaCheck token={session.token} window={window} />
        <Text accessibilityRole="header" className={ui.section}>
          You and your family
        </Text>
        <Card dark={dark} className="mt-3">
          <Text className="font-semibold text-foreground dark:text-foreground-dark">Location sharing</Text>
          <Text className="mb-3 mt-1 text-sm text-muted-foreground dark:text-muted-foreground-dark">
            {sharing === "on"
              ? untilHome
                ? "On until you get home. Your parent sees it only while their screen is open."
                : "On. Your parent sees it only while their screen is open. Never saved."
              : sharing === "paused"
                ? "Paused. Your parent sees “Sharing paused.”"
                : "Off. Your location stays on this phone."}
          </Text>
          <View className="flex-row flex-wrap gap-2">
            {sharing !== "on" ? (
              <>
                <Pressable accessibilityRole="button" onPress={() => share(false)} className="min-h-11 flex-row items-center rounded-full bg-primary px-4 dark:bg-primary-dark">
                  <MapPin size={14} color={dark ? "#1c1416" : "#f5efe3"} />
                  <Text className="ml-1.5 text-sm font-medium text-primary-foreground dark:text-primary-foreground-dark">Share</Text>
                </Pressable>
                <Pressable accessibilityRole="button" onPress={() => share(true)} className="min-h-11 flex-row items-center rounded-full border border-border px-4 dark:border-border-dark">
                  <House size={14} color={primary} />
                  <Text className="ml-1.5 text-sm text-foreground dark:text-foreground-dark">Share until I&apos;m home</Text>
                </Pressable>
              </>
            ) : (
              <>
                <Pressable accessibilityRole="button" onPress={() => changeSharing("paused")} className="min-h-11 flex-row items-center rounded-full border border-border px-4 dark:border-border-dark">
                  <PauseCircle size={14} color={primary} />
                  <Text className="ml-1.5 text-sm text-foreground dark:text-foreground-dark">Pause</Text>
                </Pressable>
                <Pressable accessibilityRole="button" onPress={() => changeSharing("off")} className="min-h-11 justify-center rounded-full px-4">
                  <Text className="text-sm text-muted-foreground dark:text-muted-foreground-dark">Stop sharing</Text>
                </Pressable>
              </>
            )}
          </View>
        </Card>
        <BackgroundSession
          token={token}
          features={segments?.features ?? []}
          windows={activeWindows(clock?.windows ?? [], segments)}
          color={primary}
        />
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
              {thread.live && (
                <CheckInControls
                  current={checkIns.find((c) => c.thread_id === thread.id) ?? null}
                  dark={dark}
                  onSend={(state, place) => send({ type: "check_in", thread_id: thread.id, state, place })}
                />
              )}
              <LiveFeed
                token={token}
                threadId={thread.id}
                notesVersion={(notesVersion[thread.id] ?? 0) + (notesVersion["*"] ?? 0)}
                commentsVersion={commentsVersion[thread.id] ?? 0}
                muted={dark ? "#c9bba9" : "#5c4f4a"}
                accent={toneColors(tokens.alert[thread.tone], dark).accent}
                student={{ live: thread.live, closed: thread.closed }}
              />
            </ThreadCard>
          ))
        )}
        <Survey token={token} />
      </ScrollView>
    </SafeAreaView>
  );
}
