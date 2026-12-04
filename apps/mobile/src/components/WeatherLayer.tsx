import { Fragment } from "react";
import { Text, View } from "react-native";
import { Marker, Polygon } from "react-native-maps";
import tokens from "../shared/tokens.json";
import { weatherSummary, type LayerLoad, type warningLines } from "../mapLayers";

type Line = ReturnType<typeof warningLines>[number];

// A warning in force is a live official alert, so it keeps the alert colour and says "Live" in
// words; drills and replays keep the drill colour and say so. Colour is never the only cue.
function colorFor(line: Line, dark: boolean): string {
  const tone = line.test ? tokens.alert.drill : tokens.alert.official;
  return dark ? tone.dark : tone.light;
}

/** Map overlays for the Weather layer (children of the MapView): each warning's area. */
export function WeatherOverlay({ lines, dark }: { lines: Line[]; dark: boolean }) {
  return (
    <>
      {lines.map((line) =>
        line.polygons.map((ring, i) => {
          const color = colorFor(line, dark);
          const middle = ring.reduce(([a, b], [lat, lon]) => [a + lat / ring.length, b + lon / ring.length], [0, 0]);
          return (
            <Fragment key={`${line.thread_id}-${i}`}>
              <Polygon
                coordinates={ring.map(([latitude, longitude]) => ({ latitude, longitude }))}
                strokeColor={color}
                strokeWidth={2}
                fillColor={`${color}22`}
              />
              {i === 0 && (
                <Marker coordinate={{ latitude: middle[0], longitude: middle[1] }} tracksViewChanges={false} zIndex={10} title={`${line.title}, ${line.until}`}>
                  <View className="rounded-full px-2 py-0.5" style={{ backgroundColor: color }}>
                    <Text className="text-xs font-semibold" style={{ color: dark ? "#1c1416" : "#ffffff" }}>
                      {line.title}
                    </Text>
                  </View>
                </Marker>
              )}
            </Fragment>
          );
        }),
      )}
    </>
  );
}

/** Under the map: each warning with a stripe, "Live" (or the drill word), its name and end time. */
export function WeatherLegend({ lines, load, dark }: { lines: Line[]; load: LayerLoad; dark: boolean }) {
  const summary = weatherSummary(lines, load);
  return (
    <View className="mt-2" accessible accessibilityLabel={`Weather. ${summary}`} accessibilityLiveRegion="polite">
      {lines.length === 0 ? (
        <Text className="text-sm text-foreground dark:text-foreground-dark">{summary}</Text>
      ) : (
        lines.map((line) => (
          <View key={line.thread_id} className="mt-1 flex-row items-stretch gap-2">
            <View className="w-1 rounded-full" style={{ backgroundColor: colorFor(line, dark) }} />
            <Text className="py-0.5 text-sm text-foreground dark:text-foreground-dark">
              <Text className="font-semibold">{line.test ? "Drill" : "Live"}</Text> · {line.title} · {line.until}
            </Text>
          </View>
        ))
      )}
      <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">
        Areas from the National Weather Service warning itself.
      </Text>
    </View>
  );
}
