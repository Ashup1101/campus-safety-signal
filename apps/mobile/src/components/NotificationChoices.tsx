import { useEffect, useRef, useState } from "react";
import { Alert, Switch, Text, View } from "react-native";
import { api, apiSend, useCampus } from "../client";
import {
  ALL_ON,
  EMERGENCY_OFF,
  choices,
  needsConfirm,
  prefsFrom,
  type NotificationKind,
  type NotificationPrefs,
} from "../notificationChoices";

/** Settings → Notifications: a switch per kind, saved to the server for this account. */
export function NotificationChoices({ token }: { token: string }) {
  const campus = useCampus();
  const [prefs, setPrefs] = useState<NotificationPrefs>(ALL_ON);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    api<unknown>("/api/notification-prefs", token).then((found) => setPrefs(prefsFrom(found)), () => {});
  }, [token]);

  // Quick taps send several saves; only the newest one's answer may set the switches.
  const latest = useRef(0);
  const save = async (kind: NotificationKind, value: boolean) => {
    const mine = ++latest.current;
    setPrefs((p) => ({ ...p, [kind]: value }));
    const response = await apiSend("/api/notification-prefs", token, "PUT", { [kind]: value }).catch(() => null);
    const answer = response?.ok ? prefsFrom(await response.json()) : null;
    if (mine !== latest.current) return;
    if (answer) {
      setPrefs(answer);
      setNote(null);
    } else {
      setPrefs((p) => ({ ...p, [kind]: !value }));
      setNote("Could not save that. Check your connection and try again.");
    }
  };
  const change = (kind: NotificationKind, value: boolean) => {
    if (!needsConfirm(kind, value)) return void save(kind, value);
    Alert.alert(EMERGENCY_OFF.title, EMERGENCY_OFF.message, [
      { text: EMERGENCY_OFF.keep, style: "cancel" },
      { text: EMERGENCY_OFF.off, style: "destructive", onPress: () => void save(kind, false) },
    ]);
  };

  return (
    <View>
      {choices(campus.institution).map((choice, i) => (
        <View
          key={choice.kind}
          className={`min-h-14 flex-row items-center gap-3 py-2 ${i > 0 ? "border-t border-border dark:border-border-dark" : ""}`}
        >
          <View className="flex-1">
            <Text className="text-base text-foreground dark:text-foreground-dark">{choice.title}</Text>
            <Text className="mt-0.5 text-xs leading-4 text-muted-foreground dark:text-muted-foreground-dark">
              {choice.detail}
            </Text>
          </View>
          <Switch
            accessibilityRole="switch"
            accessibilityLabel={choice.title}
            accessibilityHint={choice.detail}
            value={prefs[choice.kind]}
            onValueChange={(value) => change(choice.kind, value)}
          />
        </View>
      ))}
      {note && <Text className="mt-2 text-xs text-muted-foreground dark:text-muted-foreground-dark">{note}</Text>}
    </View>
  );
}
