import assert from "node:assert/strict";
import { test } from "node:test";
import { areaLines, areaRegion, avoidWords } from "./alertMap.ts";

const feature = (id, name, coordinates) => ({ id, properties: { id, name }, geometry: { coordinates } });
const FEATURES = [
  feature("kirkwood_400", "E Kirkwood Ave, 400 block (Grant to Dunn)", [[[-86.531, 39.1666], [-86.528, 39.1665]]]),
  feature("kirkwood_500", "E Kirkwood Ave, 500 block (Dunn to Indiana)", [[[-86.528, 39.1665], [-86.526, 39.1665]]]),
  feature("kirkwood_100w", "W Kirkwood Ave", [[[-86.536, 39.1666], [-86.534, 39.1666]]]),
  feature("third_100", "E 3rd St", [[[-86.53, 39.164], [-86.52, 39.164]]]),
];

test("only the named streets become map lines, as latitude and longitude", () => {
  const lines = areaLines(FEATURES, ["kirkwood_400", "kirkwood_500", "kirkwood_100w"]);
  assert.deepEqual(lines.map((l) => l.id), ["kirkwood_400-0", "kirkwood_500-0", "kirkwood_100w-0"]);
  assert.deepEqual(lines[0].coordinates[0], { latitude: 39.1666, longitude: -86.531 });
  assert.equal(avoidWords(lines), "Avoid E Kirkwood Ave · W Kirkwood Ave");
});

test("the region frames the streets and never zooms in past street names", () => {
  const region = areaRegion(areaLines(FEATURES, ["kirkwood_400", "kirkwood_100w"]));
  assert.ok(region);
  assert.ok(Math.abs(region.latitude - 39.16655) < 1e-6);
  assert.ok(region.latitudeDelta >= 0.006 && region.longitudeDelta >= 0.006);
  assert.ok(region.longitude > -86.536 && region.longitude < -86.528);
});

test("no named street: no map", () => {
  assert.equal(areaRegion(areaLines(FEATURES, [])), null);
  assert.equal(avoidWords([]), "");
});
