import { Phone } from "lucide-react-native";
import { Linking, Pressable, Text, View } from "react-native";
import { brandColor } from "../campus";
import { useCampus } from "../client";
import { callButtons } from "../contacts";
import { pressed } from "./ui";

// Large call buttons: 911 first (filled), then the campus's own numbers from its config. Each opens
// the phone app; nothing is dialed until the person taps Call there.
export function EmergencyContacts({ dark }: { dark: boolean }) {
  const campus = useCampus();
  const primary = brandColor(campus.theme, dark);
  const onPrimary = dark ? "#1c1416" : "#f5efe3";
  return (
    <View className="gap-2">
      {callButtons(campus).map((button, i) => (
        <Pressable
          key={button.url}
          accessibilityRole="button"
          accessibilityLabel={button.spoken}
          accessibilityHint="Opens the phone app"
          onPress={() => Linking.openURL(button.url).catch(() => {})}
          style={pressed}
          className={
            i === 0
              ? "min-h-14 flex-row items-center rounded-2xl bg-primary px-4 dark:bg-primary-dark"
              : "min-h-12 flex-row items-center rounded-2xl border border-border px-4 dark:border-border-dark"
          }
        >
          <Phone size={i === 0 ? 20 : 16} color={i === 0 ? onPrimary : primary} />
          <Text
            className={
              i === 0
                ? "ml-3 flex-1 text-lg font-semibold text-primary-foreground dark:text-primary-foreground-dark"
                : "ml-3 flex-1 text-base font-medium text-foreground dark:text-foreground-dark"
            }
          >
            {button.label}
          </Text>
          {i > 0 && (
            <Text className="text-sm text-muted-foreground dark:text-muted-foreground-dark">{button.number}</Text>
          )}
        </Pressable>
      ))}
    </View>
  );
}
