import { WifiOff } from "lucide-react-native";
import { useEffect } from "react";
import { AccessibilityInfo, Text, View } from "react-native";
import type { ConnectionState } from "../connection";

export const OFFLINE_TEXT = "Offline. Reconnecting. Answers you send now go out when you are back.";

/** Shown 3 s after the connection drops; read out once by VoiceOver; words, not colour alone. */
export function OfflineBanner({ status, dark }: { status: ConnectionState; dark: boolean }) {
  const offline = status === "offline";
  useEffect(() => {
    if (offline) AccessibilityInfo.announceForAccessibility(OFFLINE_TEXT);
  }, [offline]);
  if (!offline) return null;
  return (
    <View
      accessibilityLiveRegion="polite"
      accessibilityLabel={OFFLINE_TEXT}
      className="mx-4 mb-2 flex-row items-center gap-2 rounded-field border border-border bg-muted px-3 py-2 dark:border-border-dark dark:bg-muted-dark"
    >
      <WifiOff size={16} color={dark ? "#c9bba9" : "#5c4f4a"} />
      <Text className="flex-1 text-caption text-foreground dark:text-foreground-dark">{OFFLINE_TEXT}</Text>
    </View>
  );
}
