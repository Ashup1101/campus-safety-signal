import { Fragment } from "react";
import { Pressable, Text, View } from "react-native";
import { Marker, Polygon } from "react-native-maps";
import tokens from "../shared/tokens.json";
import { MAP_LABEL_ABOVE, weatherLabelPoint, weatherSummary, type LayerLoad, type warningLines } from "../mapLayers";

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
          const label = i === 0 ? weatherLabelPoint(ring) : null;
          return (
            <Fragment key={`${line.thread_id}-${i}`}>
              <Polygon
                coordinates={ring.map(([latitude, longitude]) => ({ latitude, longitude }))}
                strokeColor={color}
                strokeWidth={2}
                fillColor={`${color}22`}
              />
              {label && (
                <Marker coordinate={label} {...MAP_LABEL_ABOVE} tracksViewChanges={false} zIndex={10} title={`${line.title}, ${line.until}`}>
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
export function WeatherLegend({
  lines,
  load,
  dark,
  onFocus,
}: {
  lines: Line[];
  load: LayerLoad;
  dark: boolean;
  onFocus?: (threadId: string) => void; // a line shows its own warning on the map (v27)
}) {
  const summary = weatherSummary(lines, load);
  return (
    <View className="mt-2">
      {lines.length === 0 ? (
        <Text className="text-sm text-foreground dark:text-foreground-dark" accessibilityLabel={`Weather. ${summary}`} accessibilityLiveRegion="polite">
          {summary}
        </Text>
      ) : (
        lines.map((line) => (
          <Pressable
            key={line.thread_id}
            accessibilityRole="button"
            accessibilityLabel={`Show ${line.title} on the map`}
            accessibilityHint={`${line.test ? "Drill" : "Live"}, ${line.until.toLowerCase()}.`}
            onPress={() => onFocus?.(line.thread_id)}
            className="mt-1 min-h-11 flex-row items-stretch gap-2 active:opacity-60"
          >
            <View className="w-1 rounded-full" style={{ backgroundColor: colorFor(line, dark) }} />
            <Text className="flex-1 self-center py-0.5 text-sm text-foreground dark:text-foreground-dark">
              <Text className="font-semibold">{line.test ? "Drill" : "Live"}</Text> · {line.title} · {line.until}
            </Text>
            <Text className="self-center text-xs font-semibold text-muted-foreground dark:text-muted-foreground-dark">Show</Text>
          </Pressable>
        ))
      )}
      <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">
        Areas from the National Weather Service warning itself.
      </Text>
    </View>
  );
}
