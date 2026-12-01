import { useEffect, useRef, useState } from "react";
import { Alert, Switch, Text, View } from "react-native";
import { api, apiSend, useCampus } from "../client";
import { ListRow } from "./ui/ListRow";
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
        <ListRow key={choice.kind} label={choice.title} detail={choice.detail} first={i === 0}>
          <Switch
            accessibilityRole="switch"
            accessibilityLabel={choice.title}
            accessibilityHint={choice.detail}
            value={prefs[choice.kind]}
            onValueChange={(value) => change(choice.kind, value)}
          />
        </ListRow>
      ))}
      {note && <Text className="mt-2 text-caption text-muted-foreground dark:text-muted-foreground-dark">{note}</Text>}
    </View>
  );
}
