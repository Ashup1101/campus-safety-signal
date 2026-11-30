// Which "High" labels the map shows: streets close together share one label, so labels never pile
// up. Every street line is still drawn; only the text labels thin out. Pure (node --test).

export interface LabelPoint {
  id: string;
  latitude: number;
  longitude: number;
}

const METERS_PER_DEGREE = 111_320;

function meters(a: LabelPoint, b: LabelPoint): number {
  const dLat = (a.latitude - b.latitude) * METERS_PER_DEGREE;
  const dLon = (a.longitude - b.longitude) * METERS_PER_DEGREE * Math.cos((a.latitude * Math.PI) / 180);
  return Math.hypot(dLat, dLon);
}

/** The labels to show: in id order, a label is kept only if no kept label is within minMeters. At
 * the app's default zoom one "High" pill is about 130 m wide, so 200 m leaves a clear gap. */
export function thinLabels<T extends LabelPoint>(points: T[], minMeters = 200): T[] {
  const kept: T[] = [];
  for (const point of [...points].sort((a, b) => a.id.localeCompare(b.id))) {
    if (kept.every((other) => meters(point, other) >= minMeters)) kept.push(point);
  }
  return kept;
}
