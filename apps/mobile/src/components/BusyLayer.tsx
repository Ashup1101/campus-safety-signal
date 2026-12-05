import { Users } from "lucide-react-native";
import { Fragment } from "react";
import { Text, View } from "react-native";
import { Circle, Marker, Polygon, Polyline } from "react-native-maps";
import { BUSY_RULE, BUSY_WORDS, type BusyLevel, type BusyNow, type SegmentFeature } from "../shared/api";
import tokens from "../shared/tokens.json";
import { CROWDED_WORDS, areaLabelPoint, busyBlocks, busySummary, labelCap, reportedAreasOnly, reportedBlocks, reportedLabel } from "../busyNow";
import { MAP_LABEL_ABOVE, type LayerLoad } from "../mapLayers";

// Busy now: a calm people colour (never the alert red or the activity oranges). Busy is dashed,
// Very busy solid and thicker, and every place is named in words, so colour is never the only cue.
// Places students say are crowded (v26) are drawn in plain ink with a dotted line and a people
// icon on their label: a different pattern and shape, never a colour of their own, never red.
const DASH = [10, 7];
const DOTS = [1, 7]; // round caps on a block make these dots
const AREA_DOTS = [3, 5]; // a shape's edge has no round caps: short dashes along it
const INK = "#1c1416";
const CREAM = "#f4ede4";

function CrowdedLabel({ text, background, ink }: { text: string; background: string; ink: string }) {
  return (
    <View className="flex-row items-center gap-1 rounded-full px-2 py-0.5" style={{ backgroundColor: background }}>
      <Users size={12} color={ink} />
      <Text className="text-xs font-semibold" style={{ color: ink }}>
        {text}
      </Text>
    </View>
  );
}

function path(line: number[][]) {
  return line.map(([longitude, latitude]) => ({ latitude, longitude }));
}

/** Map overlays for the Busy now layer (children of the MapView). */
export function BusyOverlay({ features, busy, dark }: { features: SegmentFeature[]; busy: BusyNow | null; dark: boolean }) {
  const tone = dark ? "dark" : "light";
  const casing = dark ? "#160f11" : "#fbf8f1";
  const dash = (level: BusyLevel) => (level === "busy" ? DASH : undefined);
  const ink = dark ? CREAM : INK;
  const said = new Set((busy?.reported ?? []).map((p) => p.id));
  const labelled = labelCap(busy); // at most 6 names on the map; the summary names every place
  return (
    <>
      {reportedBlocks(features, busy).map((feature) =>
        feature.geometry.coordinates.map((line, i) => (
          <Fragment key={`said-${feature.id}-${i}`}>
            <Polyline coordinates={path(line)} strokeColor={casing} strokeWidth={7} lineCap="round" zIndex={2} />
            <Polyline coordinates={path(line)} strokeColor={ink} strokeWidth={4} lineCap="round" lineDashPattern={DOTS} zIndex={3} />
          </Fragment>
        )),
      )}
      {reportedAreasOnly(busy).map((place) => {
        const label = labelled.has(place.id) ? areaLabelPoint(place) : null;
        return (
          <Fragment key={`said-area-${place.id}`}>
            {place.circle ? (
              <Circle
                center={{ latitude: place.circle.lat, longitude: place.circle.lon }}
                radius={place.circle.radius_m}
                strokeColor={ink}
                strokeWidth={2}
                fillColor={`${ink}14`}
                lineDashPattern={AREA_DOTS}
              />
            ) : (
              <Polygon
                coordinates={(place.polygon ?? []).map(([latitude, longitude]) => ({ latitude, longitude }))}
                strokeColor={ink}
                strokeWidth={2}
                fillColor={`${ink}14`}
                lineDashPattern={AREA_DOTS}
              />
            )}
            {label && (
              <Marker coordinate={label} {...MAP_LABEL_ABOVE} tracksViewChanges={false} zIndex={10} title={`${place.name}: ${CROWDED_WORDS}`}>
                <CrowdedLabel text={reportedLabel(place.name, null)} background={ink} ink={casing} />
              </Marker>
            )}
          </Fragment>
        );
      })}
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
        const label = labelled.has(area.id) ? areaLabelPoint(area) : null;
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
              <Marker
                coordinate={label}
                {...MAP_LABEL_ABOVE}
                tracksViewChanges={false}
                zIndex={10}
                title={said.has(area.id) ? `${area.name}: ${BUSY_WORDS[area.level]}, ${CROWDED_WORDS}` : `${area.name}: ${BUSY_WORDS[area.level]}`}
              >
                {said.has(area.id) ? (
                  <CrowdedLabel text={reportedLabel(area.name, BUSY_WORDS[area.level])} background={color} ink={dark ? INK : "#ffffff"} />
                ) : (
                  <View className="rounded-full px-2 py-0.5" style={{ backgroundColor: color }}>
                    <Text className="text-xs font-semibold" style={{ color: dark ? INK : "#ffffff" }}>
                      {area.name} · {BUSY_WORDS[area.level]}
                    </Text>
                  </View>
                )}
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
  const ink = dark ? CREAM : INK;
  return (
    <View className="mt-2" accessible accessibilityLabel={`Busy now. ${summary} ${BUSY_RULE}`} accessibilityLiveRegion="polite">
      <View className="flex-row flex-wrap gap-x-5 gap-y-2">
        {(["busy", "very_busy"] as const).map((level) => (
          <View key={level} className="flex-row items-center gap-2">
            <Swatch level={level} dark={dark} />
            <Text className="text-xs text-foreground dark:text-foreground-dark">{BUSY_WORDS[level]}</Text>
          </View>
        ))}
        {busy?.reports_enabled && (
          <View className="flex-row items-center gap-2">
            <Users size={14} color={ink} />
            <Text className="text-xs text-foreground dark:text-foreground-dark">{CROWDED_WORDS}</Text>
          </View>
        )}
      </View>
      <Text className="mt-2 text-sm text-foreground dark:text-foreground-dark">{summary}</Text>
      <Text className="mt-1 text-xs text-muted-foreground dark:text-muted-foreground-dark">{BUSY_RULE}</Text>
    </View>
  );
}
