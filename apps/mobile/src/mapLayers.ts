// The map's three layers (v25): what each shows, in the order of the switch above the map.
export type MapLayer = "activity" | "busy" | "weather";

export const LAYERS: { id: MapLayer; label: string; hint: string }[] = [
  { id: "activity", label: "Activity", hint: "Street activity from past reports, by time of night" },
  { id: "busy", label: "Busy now", hint: "Places where 5 or more students are right now, never who" },
  { id: "weather", label: "Weather", hint: "Weather warnings in force for this area" },
];
