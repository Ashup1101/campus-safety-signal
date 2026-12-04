import * as Location from "expo-location";
import * as SecureStore from "expo-secure-store";
import { Users } from "lucide-react-native";
import { useEffect, useState } from "react";
import { AccessibilityInfo, Pressable, Text, View } from "react-native";
import { apiSend } from "../client";
import {
  EXPLAINER,
  EXPLAINER_KEY,
  REPORT_BUTTON,
  REPORT_LABEL,
  UNDO_LABEL,
  canUndo,
  explainerNeeded,
  resultFromResponse,
  resultWords,
  type ReportResult,
} from "../crowdReport";

type Phase = "idle" | "explain" | "locating" | "sending";

/** "Crowded here?" under the Busy now map (students only, v26). The phone's point is read once,
 *  sent with the report and never kept; the result is a sentence VoiceOver reads. */
export function CrowdReportButton({ token, connected, dark }: { token: string; connected: boolean; dark: boolean }) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [result, setResult] = useState<ReportResult | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (result?.kind !== "sent") return;
    const timer = setInterval(() => setNow(Date.now()), 30_000); // Undo goes away when it expires
    return () => clearInterval(timer);
  }, [result]);

  const finish = (next: ReportResult) => {
    setResult(next);
    setPhase("idle");
    AccessibilityInfo.announceForAccessibility(resultWords(next));
  };

  const report = async () => {
    if (!connected) return finish({ kind: "offline" });
    setPhase("locating");
    const permission = await Location.requestForegroundPermissionsAsync().catch(() => null);
    if (!permission?.granted) return finish({ kind: "no_permission" });
    const found = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.Balanced }).catch(() => null);
    if (!found) return finish({ kind: "failed" });
    setPhase("sending");
    try {
      const response = await apiSend("/api/crowd-reports", token, "POST", {
        lat: found.coords.latitude,
        lon: found.coords.longitude,
      });
      const body = (await response.json().catch(() => ({}))) as { place?: string; until?: string; detail?: string };
      finish(resultFromResponse(response.status, body));
    } catch {
      finish({ kind: "offline" });
    }
  };

  const start = async () => {
    const seen = await SecureStore.getItemAsync(EXPLAINER_KEY).catch(() => null);
    if (explainerNeeded(seen)) return setPhase("explain");
    await report();
  };

  const agree = async () => {
    await SecureStore.setItemAsync(EXPLAINER_KEY, "yes").catch(() => undefined);
    await report();
  };

  const undo = async () => {
    const response = await apiSend("/api/crowd-reports", token, "DELETE").catch(() => null);
    if (!response?.ok) return AccessibilityInfo.announceForAccessibility("Couldn't take your report back. Try again.");
    setResult(null);
    AccessibilityInfo.announceForAccessibility("Your crowded report was taken back.");
  };

  const busyNow = phase === "locating" || phase === "sending";
  const ink = dark ? "#f4ede4" : "#1c1416";

  if (phase === "explain") {
    return (
      <View className="mt-3 rounded-xl bg-card p-4 dark:bg-card-dark" accessibilityViewIsModal>
        <Text accessibilityRole="header" className="text-base font-semibold text-foreground dark:text-foreground-dark">
          {EXPLAINER.title}
        </Text>
        <Text className="mt-1 text-sm text-foreground dark:text-foreground-dark">{EXPLAINER.body}</Text>
        <View className="mt-3 flex-row gap-3">
          <Pressable accessibilityRole="button" onPress={agree} className="min-h-11 flex-1 items-center justify-center rounded-full bg-foreground dark:bg-foreground-dark">
            <Text className="font-medium text-background dark:text-background-dark">{EXPLAINER.report}</Text>
          </Pressable>
          <Pressable accessibilityRole="button" onPress={() => setPhase("idle")} className="min-h-11 flex-1 items-center justify-center rounded-full bg-muted dark:bg-muted-dark">
            <Text className="font-medium text-foreground dark:text-foreground-dark">{EXPLAINER.notNow}</Text>
          </Pressable>
        </View>
      </View>
    );
  }

  return (
    <View className="mt-3">
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={REPORT_LABEL}
        accessibilityState={{ disabled: busyNow, busy: busyNow }}
        disabled={busyNow}
        onPress={start}
        className="min-h-11 flex-row items-center justify-center gap-2 self-start rounded-full bg-muted px-4 dark:bg-muted-dark"
      >
        <Users size={18} color={ink} />
        <Text className="font-medium text-foreground dark:text-foreground-dark">
          {phase === "locating" ? "Finding your place…" : phase === "sending" ? "Sending…" : REPORT_BUTTON}
        </Text>
      </Pressable>
      {result && (
        <View className="mt-2 flex-row flex-wrap items-center gap-3" accessibilityLiveRegion="polite">
          <Text className="flex-1 text-sm text-foreground dark:text-foreground-dark">{resultWords(result)}</Text>
          {canUndo(result, now) && (
            <Pressable accessibilityRole="button" accessibilityLabel={UNDO_LABEL} onPress={undo} className="min-h-11 justify-center px-2">
              <Text className="font-medium text-foreground underline dark:text-foreground-dark">Undo</Text>
            </Pressable>
          )}
        </View>
      )}
    </View>
  );
}
