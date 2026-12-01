import { Phone } from "lucide-react-native";
import { Linking, View } from "react-native";
import { brandColor } from "../campus";
import { useCampus } from "../client";
import { callButtons } from "../contacts";
import { Button } from "./ui/Button";

// Large call buttons: 911 first (filled), then the campus's own numbers from its config. Each opens
// the phone app; nothing is dialed until the person taps Call there.
export function EmergencyContacts({ dark }: { dark: boolean }) {
  const campus = useCampus();
  const primary = brandColor(campus.theme, dark);
  const onPrimary = dark ? "#1c1416" : "#f5efe3";
  return (
    <View className="gap-2">
      {callButtons(campus).map((button, i) => (
        <Button
          key={button.url}
          title={i === 0 ? button.label : `${button.label} · ${button.number}`}
          variant={i === 0 ? "primary" : "secondary"}
          size={i === 0 ? "lg" : "md"}
          full
          icon={<Phone size={i === 0 ? 20 : 16} color={i === 0 ? onPrimary : primary} />}
          accessibilityLabel={button.spoken}
          accessibilityHint="Opens the phone app"
          onPress={() => Linking.openURL(button.url).catch(() => {})}
        />
      ))}
    </View>
  );
}
