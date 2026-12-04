import { Fragment } from "react";
import { useCampus } from "../client";
import { placeName, region } from "../campus";
import { thinLabels } from "../labels";
import { Text, View } from "react-native";
import MapView, { Marker, Polyline } from "react-native-maps";
import {
  levelFor,
  pointText,
  type BusyNow,
  type IncidentPoints,
  type SegmentFeature,
  type Segments,
  type Student,
  type TimeWindow,
} from "../shared/api";
import tokens from "../shared/tokens.json";
import { MAP_LABEL_ABOVE, type MapLayer } from "../mapLayers";
import { BusyOverlay } from "./BusyLayer";
import { WeatherOverlay } from "./WeatherLayer";
import type { warningLines } from "../mapLayers";

// Native markers are costly on a phone: the newest dots only (the server sends newest first).
export const MAX_DOTS = 150;
const DOT = { light: "#3a2326", dark: "#f3ede1" };


function path(line: number[][]) {
  return line.map(([longitude, latitude]) => ({ latitude, longitude }));
}

function middle(feature: SegmentFeature) {
  const line = feature.geometry.coordinates[Math.floor(feature.geometry.coordinates.length / 2)];
  const [longitude, latitude] = line[Math.floor(line.length / 2)];
  return { latitude, longitude };
}

// Activity streets: teal / amber / deep orange (no glow, same as the web); Elevated and High get a
// crisp casing (quiet streets skip it: about 1,300 generated streets would double the overlays).
// High is also thicker and labeled. Dots: filled = address, ring = block or street stretch.
export function ActivityMap({
  segments,
  window,
  dark,
  onSelect,
  points = null,
  students = [],
  layer = "activity",
  busy = null,
  weather = [],
}: {
  segments: Segments | null;
  window: TimeWindow;
  dark: boolean;
  onSelect: (feature: SegmentFeature) => void;
  points?: IncidentPoints | null;
  students?: Student[]; // parent screens: linked students sharing right now (never stored)
  layer?: MapLayer; // Activity draws streets, dots and labels; the other layers draw their own
  busy?: BusyNow | null; // Busy now: blocks and places with 5 or more students, as words
  weather?: ReturnType<typeof warningLines>; // Weather: warnings in force with their areas
}) {
  const campus = useCampus();
  const features = layer === "activity" ? (segments?.features ?? []) : [];
  const tone = dark ? "dark" : "light";
  return (
    <MapView
      style={{ flex: 1 }}
      key={campus.id} // a campus answering after the first paint re-centers the map once
      initialRegion={region(campus, 0.016)}
      showsUserLocation
      showsPointsOfInterests={false}
      userInterfaceStyle={tone}
    >
      {features.map((feature) => {
        const { level } = levelFor(feature, window);
        const color = tokens.activity[level][tone];
        return feature.geometry.coordinates.map((line, i) => (
          <Fragment key={`${feature.id}-${i}`}>
            {level !== "quiet" && (
              <Polyline
                coordinates={path(line)}
                strokeColor={dark ? "#160f11" : "#fbf8f1"}
                strokeWidth={tokens.activity[level].width + (level === "high" ? 4 : 3)}
                lineCap="round"
              />
            )}
            <Polyline
              coordinates={path(line)}
              strokeColor={color}
              strokeWidth={tokens.activity[level].width}
              lineCap="round"
              tappable
              onPress={() => onSelect(feature)}
            />
          </Fragment>
        ));
      })}
      {(layer === "activity" ? (points?.features ?? []) : []).slice(0, MAX_DOTS).map((p, i) => (
        <Marker
          key={`${p.properties.day}-${p.properties.precision}-${p.geometry.coordinates.join(",")}-${i}`}
          coordinate={{ latitude: p.geometry.coordinates[1], longitude: p.geometry.coordinates[0] }}
          title={pointText(p.properties)}
          tracksViewChanges={false}
        >
          <View
            className="size-2.5 rounded-full border-[1.5px]"
            style={{
              borderColor: DOT[tone],
              backgroundColor: p.properties.precision === "address" ? DOT[tone] : "transparent",
            }}
          />
        </Marker>
      ))}
      {layer === "busy" && <BusyOverlay features={segments?.features ?? []} busy={busy} dark={dark} />}
      {layer === "weather" && <WeatherOverlay lines={weather} dark={dark} />}
      {students
        .filter((s) => s.sharing === "on" && s.location)
        .map((s) => (
          <Marker
            key={`student-${s.id}`}
            coordinate={{ latitude: s.location!.lat, longitude: s.location!.lon }}
            title={`${s.name}, sharing now`}
            pinColor={tokens.student[tone]}
          />
        ))}
      {/* Labels last, so incident dots never cover their text. */}
      {thinLabels(
        features
          .filter((feature) => levelFor(feature, window).level === "high")
          .map((feature) => ({ id: feature.id, feature, ...middle(feature) })),
      ).map(({ feature, latitude, longitude }) => (
          <Marker
            key={`${feature.id}-label`}
            coordinate={{ latitude, longitude }}
            {...MAP_LABEL_ABOVE}
            zIndex={10} // above incident dots (iOS orders markers by zIndex, not by drawing order)
            tracksViewChanges={false}
            onPress={() => onSelect(feature)}
          >
            <View className="rounded-full px-2 py-0.5" style={{ backgroundColor: tokens.activity.high[tone] }}>
              <Text className="text-xs font-semibold text-white">{tokens.activity.high.label}</Text>
            </View>
          </Marker>
        ))}
    </MapView>
  );
}
