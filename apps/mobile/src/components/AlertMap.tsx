import { MapPin } from "lucide-react-native";
import { Text, View } from "react-native";
import MapView, { Polyline } from "react-native-maps";
import { areaLines, areaRegion, avoidWords } from "../alertMap";
import type { SegmentFeature } from "../shared/api";

// The alert's streets on a real map (v24 redesign): street names from Apple Maps, the named
// streets drawn in the alert's colour, and the student's own blue dot. The dot is drawn by the
// phone and never sent anywhere. Fixed in place so scrolling the alert never moves the map.
export function AlertMap({
  features,
  area,
  accent,
  dark,
  muted,
}: {
  features: SegmentFeature[];
  area: string[];
  accent: string;
  dark: boolean;
  muted: string;
}) {
  const lines = areaLines(features, area);
  const region = areaRegion(lines);
  if (!region) return null;
  const avoid = avoidWords(lines);
  return (
    <View className="mt-3">
      <View className="overflow-hidden rounded-card border border-border dark:border-border-dark">
        <MapView
          style={{ height: 240 }}
          initialRegion={region}
          showsUserLocation
          showsMyLocationButton={false}
          showsPointsOfInterests={false}
          scrollEnabled={false}
          rotateEnabled={false}
          pitchEnabled={false}
          userInterfaceStyle={dark ? "dark" : "light"}
          accessibilityLabel={`Map: ${avoid}. Your own location shows as a blue dot and stays on this phone.`}
        >
          {lines.map((line) => (
            <Polyline key={line.id} coordinates={line.coordinates} strokeColor={accent} strokeWidth={7} lineCap="round" />
          ))}
        </MapView>
      </View>
      <View className="mt-2 flex-row items-center gap-2">
        <MapPin size={16} color={accent} />
        <Text className="flex-1 text-sm font-medium text-foreground dark:text-foreground-dark">{avoid}</Text>
      </View>
      <Text className="mt-0.5 text-xs text-muted-foreground dark:text-muted-foreground-dark" style={{ color: muted }}>
        Blue dot is you. It stays on this phone.
      </Text>
    </View>
  );
}
