import { Fragment } from "react";
import { Text, View } from "react-native";
import { Circle, Marker, Polygon, Polyline } from "react-native-maps";
import { BUSY_RULE, BUSY_WORDS, type BusyLevel, type BusyNow, type SegmentFeature } from "../shared/api";
import tokens from "../shared/tokens.json";
import { areaLabelPoint, busyBlocks, busySummary } from "../busyNow";
import { MAP_LABEL_ABOVE, type LayerLoad } from "../mapLayers";

// Busy now: a calm people colour (never the alert red or the activity oranges). Busy is dashed,
// Very busy solid and thicker, and every place is named in words, so colour is never the only cue.
const DASH = [10, 7];
const INK = "#1c1416";

function path(line: number[][]) {
  return line.map(([longitude, latitude]) => ({ latitude, longitude }));
}

/** Map overlays for the Busy now layer (children of the MapView). */
export function BusyOverlay({ features, busy, dark }: { features: SegmentFeature[]; busy: BusyNow | null; dark: boolean }) {
  const tone = dark ? "dark" : "light";
  const casing = dark ? "#160f11" : "#fbf8f1";
  const dash = (level: BusyLevel) => (level === "busy" ? DASH : undefined);
  return (
    <>
      {busyBlocks(features, busy).map(({ feature, level }) =>
        feature.geometry.coordinates.map((line, i) => (
          <Fragment key={`busy-${feature.id}-${i}`}>
            <Polyline coordinates={path(line)} strokeColor={casing} strokeWidth={tokens.busy[level].width + 3} lineCap="round" />
            <Polyline
              coordinates={path(line)}
              strokeColor={tokens.busy[level][tone]}
              strokeWidth={tokens.busy[level].width}
              lineCap="round"
              lineDashPattern={dash(level)}
            />
          </Fragment>
        )),
      )}
      {(busy?.areas ?? []).map((area) => {
        const color = tokens.busy[area.level][tone];
        const label = areaLabelPoint(area);
        return (
          <Fragment key={`area-${area.id}`}>
            {area.circle ? (
              <Circle
                center={{ latitude: area.circle.lat, longitude: area.circle.lon }}
                radius={area.circle.radius_m}
                strokeColor={color}
                strokeWidth={2}
                fillColor={`${color}2e`}
                lineDashPattern={dash(area.level)}
              />
            ) : (
              <Polygon
                coordinates={(area.polygon ?? []).map(([latitude, longitude]) => ({ latitude, longitude }))}
                strokeColor={color}
                strokeWidth={2}
                fillColor={`${color}2e`}
                lineDashPattern={dash(area.level)}
              />
            )}
            {label && (
              <Marker coordinate={label} {...MAP_LABEL_ABOVE} tracksViewChanges={false} zIndex={10} title={`${area.name}: ${BUSY_WORDS[area.level]}`}>
                <View className="rounded-full px-2 py-0.5" style={{ backgroundColor: color }}>
                  <Text className="text-xs font-semibold" style={{ color: dark ? INK : "#ffffff" }}>
                    {area.name} · {BUSY_WORDS[area.level]}
                  </Text>
                </View>
              </Marker>
            )}
          </Fragment>
        );
      })}
    </>
  );
}

function Swatch({ level, dark }: { level: BusyLevel; dark: boolean }) {
  const color = tokens.busy[level][dark ? "dark" : "light"];
  if (level === "very_busy") return <View className="h-1.5 w-7 rounded-full" style={{ backgroundColor: color }} />;
  return (
    <View className="w-7 flex-row justify-between">
      {[0, 1, 2].map((i) => (
        <View key={i} className="h-1 w-1.5 rounded-full" style={{ backgroundColor: color }} />
      ))}
    </View>
  );
}

/** Under the map: the key in words, the busiest places by name (or the honest empty line), and
 *  the rule. Read as one sentence by VoiceOver and announced when it changes. */
export function BusyLegend({ busy, load, dark }: { busy: BusyNow | null; load: LayerLoad; dark: boolean }) {
  const summary = busySummary(busy, load);
  return (
    <View className="mt-2" accessible accessibilityLabel={`Busy now. ${summary} ${BUSY_RULE}`} accessibilityLiveRegion="polite">
      <View className="flex-row gap-5">
        {(["busy", "very_busy"] as const).map((level) => (
          <View key={level} className="flex-row items-center gap-2">
            <Swatch level={level} dark={dark} />
            <Text className="text-xs text-foreground dark:text-foreground-dark">{BUSY_WORDS[level]}</Text>
          </View>
        ))}
      </View>
      <Text className="mt-2 text-sm text-foreground dark:text-foreground-dark">{summary}</Text>
      <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">{BUSY_RULE}</Text>
    </View>
  );
}
