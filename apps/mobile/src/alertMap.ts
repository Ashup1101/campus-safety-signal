// The streets an alert names, ready for a real map (v24 redesign): one line per named segment and
// a region that frames them. Pure, so node --test can check it. The student's own blue dot is
// drawn by the phone's map itself and never passes through here.

export interface MapLine {
  id: string;
  name: string;
  coordinates: { latitude: number; longitude: number }[];
}

export interface MapRegion {
  latitude: number;
  longitude: number;
  latitudeDelta: number;
  longitudeDelta: number;
}

type Feature = { id: string; properties: { id: string; name: string }; geometry: { coordinates: number[][][] } };

const MIN_DELTA = 0.006; // about 650 m: never zoomed in so far that the streets lose their names

export function areaLines(features: Feature[], area: string[]): MapLine[] {
  const wanted = new Set(area);
  return features
    .filter((f) => wanted.has(f.properties.id))
    .flatMap((f) =>
      f.geometry.coordinates.map((line, index) => ({
        id: `${f.properties.id}-${index}`,
        name: f.properties.name,
        coordinates: line.map(([lon, lat]) => ({ latitude: lat, longitude: lon })),
      })),
    );
}

export function areaRegion(lines: MapLine[]): MapRegion | null {
  const points = lines.flatMap((l) => l.coordinates);
  if (points.length === 0) return null;
  const lats = points.map((p) => p.latitude);
  const lons = points.map((p) => p.longitude);
  const [south, north, west, east] = [Math.min(...lats), Math.max(...lats), Math.min(...lons), Math.max(...lons)];
  return {
    latitude: (south + north) / 2,
    longitude: (west + east) / 2,
    latitudeDelta: Math.max((north - south) * 1.6, MIN_DELTA),
    longitudeDelta: Math.max((east - west) * 1.4, MIN_DELTA),
  };
}

// "Avoid E Kirkwood Ave · W Kirkwood Ave": each street once, without the block details that segment
// names carry ("E Kirkwood Ave, 400 block (Grant to Dunn)").
export function avoidWords(lines: MapLine[]): string {
  const streets = [...new Set(lines.map((l) => l.name.split(",")[0].trim()).filter(Boolean))];
  return streets.length ? `Avoid ${streets.join(" · ")}` : "";
}
