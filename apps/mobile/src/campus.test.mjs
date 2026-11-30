// The campus look in the app: IU first, a campus's own colors and map, nothing unsafe. Made-up campus.
import assert from "node:assert/strict";
import { test } from "node:test";
import { brandColor, campusArea, region, themeVars } from "./campus.ts";
import { IU, withDefaults } from "./shared/campus.ts";

const ESU = {
  ...IU,
  short_name: "Example State",
  institution: "Example State",
  theme: { primary: "#1f4e79", primary_dark: "#8fb8de" },
  map: { ...IU.map, center: [41.5, -90.5], campus: { lat: 41.5, lon: -90.5, radius_m: 900 } },
};

test("IU first and an older server keeps IU's look", () => {
  assert.equal(withDefaults(null), IU);
  assert.deepEqual(withDefaults({ short_name: "IU Bloomington" }).theme, IU.theme);
  assert.deepEqual(themeVars(IU.theme), { "--color-primary": "#9b1c31", "--color-primary-dark": "#e8667a" });
});

test("a campus's own colors, region and circle", () => {
  const esu = withDefaults(ESU);
  assert.equal(brandColor(esu.theme, false), "#1f4e79");
  assert.equal(brandColor(esu.theme, true), "#8fb8de");
  assert.deepEqual(region(esu, 0.016), { latitude: 41.5, longitude: -90.5, latitudeDelta: 0.016, longitudeDelta: 0.016 });
  assert.deepEqual(campusArea(esu), { lat: 41.5, lon: -90.5, radius_m: 900 });
});

test("unsafe colors and links are refused", () => {
  const hostile = withDefaults({ ...ESU, theme: { primary: "red", primary_dark: "#000000" }, resources: [{ label: "x", url: "http://a.example.edu" }] });
  assert.deepEqual(hostile.theme, IU.theme);
  assert.deepEqual(hostile.resources, IU.resources);
});

test("place names, service area and the demo home follow the campus", async () => {
  const { homeFor, placeName, serves } = await import("./campus.ts");
  const esu = withDefaults({ ...ESU, map: { ...ESU.map, service_area: [[41.3, -90.8], [41.7, -90.2]] } });
  assert.equal(placeName(IU), "Bloomington");
  assert.equal(placeName(esu), "Example State");
  assert.ok(serves(IU, 39.17, -86.52) && !serves(esu, 39.17, -86.52));
  const demoHome = { lat: 39.16862, lon: -86.51745 };
  assert.deepEqual(homeFor(IU, demoHome), demoHome);
  assert.deepEqual(homeFor(esu, demoHome), { lat: 41.5, lon: -90.5 });
  assert.deepEqual(region(IU, 0.016).latitude, 39.1678);
});

test("the check-in band uses the campus circle", async () => {
  const { bandOf } = await import("./shared/api.ts");
  const home = { lat: 41.6, lon: -90.6, radius_m: 150 };
  const onEsuCampus = { lat: 41.5, lon: -90.5 }; // the test campus's circle center
  assert.equal(bandOf(onEsuCampus, home, campusArea(withDefaults(ESU))), "nearby"); // on its campus
  assert.equal(bandOf(onEsuCampus, home, campusArea(IU)), "away"); // IU's circle is elsewhere
});
