"use client";

import "maplibre-gl/dist/maplibre-gl.css";
import type { GeoJSONSource, Map as MapLibre, Popup } from "maplibre-gl";
import { useEffect, useRef, useState } from "react";
import { WORKER_URL, baseStyle } from "@/components/activity-map";
import { mapCenter } from "@/lib/campus";
import { api, color, tokens, useCampus } from "@/lib/client";
import {
  WEATHER_REFRESH_MS,
  warningBounds,
  warningRow,
  weatherHeadline,
  weatherStale,
  type ConsoleWarning,
  type WeatherLoad,
} from "@/lib/console";
import { campusTime } from "@/shared/api";

// Weather warnings can reach far past campus, so this map has no campus bounds: it fits the
// warnings in force, or rests on campus when there are none.

function areas(warnings: ConsoleWarning[], clock: (iso: string) => string) {
  return {
    type: "FeatureCollection" as const,
    features: warnings.flatMap((w) => {
      const row = warningRow(w, clock);
      return w.polygons
        .filter((ring) => ring.length >= 3)
        .map((ring) => ({
          type: "Feature" as const,
          geometry: {
            type: "Polygon" as const,
            coordinates: [[...ring, ring[0]].map(([lat, lon]) => [lon, lat])],
          },
          properties: { test: w.test, text: `${row.label} · ${row.title} · ${row.until}. From ${row.from}.` },
        }));
    }),
  };
}

/** The console's Weather tab (v27): warnings in force on a map and as a list, in words. */
export function ConsoleWeather({ token, dark }: { token: string; dark: boolean }) {
  const campus = useCampus();
  const clock = (iso: string) => campusTime(iso, campus.timezone);
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibre | null>(null);
  const [ready, setReady] = useState(false);
  const [warnings, setWarnings] = useState<ConsoleWarning[] | null>(null);
  const [load, setLoad] = useState<WeatherLoad>("loading");
  const [lastOk, setLastOk] = useState<number | null>(null);

  // Every minute, and again when the tab comes back into view; a failed check keeps the last list.
  useEffect(() => {
    let live = true;
    const check = () =>
      api<{ warnings: ConsoleWarning[] }>("/api/console/weather", token)
        .then((body) => {
          if (!live) return;
          setWarnings(body.warnings);
          setLoad("ok");
          setLastOk(Date.now());
        })
        .catch(() => live && setLoad("error"));
    check();
    const timer = window.setInterval(check, WEATHER_REFRESH_MS);
    const onShow = () => document.visibilityState === "visible" && check();
    document.addEventListener("visibilitychange", onShow);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onShow);
    };
  }, [token]);

  useEffect(() => {
    let cancelled = false;
    let instance: MapLibre | null = null;
    let popup: Popup | null = null;
    (async () => {
      const maplibre = await import("maplibre-gl");
      maplibre.setWorkerUrl(WORKER_URL);
      const { Protocol } = await import("pmtiles");
      if (cancelled || !container.current) return;
      maplibre.addProtocol("pmtiles", new Protocol().tile);
      const created = new maplibre.Map({
        container: container.current,
        style: baseStyle(dark),
        center: mapCenter(campus),
        zoom: 8,
        attributionControl: { compact: true },
      });
      instance = created;
      created.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      created.on("load", () => {
        const tone = dark ? "dark" : "light";
        const fill = ["case", ["get", "test"], tokens.alert.drill[tone], tokens.alert.official[tone]];
        created.addSource("warnings", { type: "geojson", data: areas([], clock) });
        created.addLayer({
          id: "warnings-fill",
          type: "fill",
          source: "warnings",
          paint: { "fill-color": fill as never, "fill-opacity": 0.18 },
        });
        // Drills get a dashed edge, so the two never differ by colour alone.
        created.addLayer({
          id: "warnings-live-edge",
          type: "line",
          source: "warnings",
          filter: ["!", ["get", "test"]],
          paint: { "line-color": tokens.alert.official[tone], "line-width": 2 },
        });
        created.addLayer({
          id: "warnings-drill-edge",
          type: "line",
          source: "warnings",
          filter: ["get", "test"],
          paint: { "line-color": tokens.alert.drill[tone], "line-width": 2, "line-dasharray": [2, 2] },
        });
        created.on("click", "warnings-fill", (e) => {
          const body = document.createElement("p");
          body.textContent = String(e.features?.[0]?.properties?.text ?? "");
          body.style.color = "#1c1416"; // MapLibre popups are white in both themes
          popup?.remove();
          popup = new maplibre.Popup({ closeButton: true, maxWidth: "260px" })
            .setLngLat(e.lngLat)
            .setDOMContent(body)
            .addTo(created);
        });
        created.on("mouseenter", "warnings-fill", () => (created.getCanvas().style.cursor = "pointer"));
        created.on("mouseleave", "warnings-fill", () => (created.getCanvas().style.cursor = ""));
        map.current = created;
        setReady(true);
      });
    })();
    return () => {
      cancelled = true;
      map.current = null;
      setReady(false);
      popup?.remove();
      instance?.remove();
    };
    // The map is rebuilt only for a theme change; the campus centre is read once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dark]);

  useEffect(() => {
    if (!ready || !map.current) return;
    const shown = warnings ?? [];
    (map.current.getSource("warnings") as GeoJSONSource | undefined)?.setData(areas(shown, clock));
    const bounds = warningBounds(shown);
    if (bounds) map.current.fitBounds(bounds, { padding: 40, maxZoom: 11, duration: 0 });
    else map.current.jumpTo({ center: mapCenter(campus), zoom: 11 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready, warnings, campus]);

  const rows = (warnings ?? []).map((w) => ({ id: w.thread_id, test: w.test, ...warningRow(w, clock) }));
  return (
    <div className="space-y-3">
      <p role="status" className="text-body">
        {weatherHeadline(warnings, load)}
        {weatherStale(load, lastOk, clock) && (
          <span className="block text-caption text-muted-foreground">{weatherStale(load, lastOk, clock)}</span>
        )}
      </p>
      <div
        ref={container}
        role="img"
        aria-label="Map of the weather warning areas in force. The list below names each one."
        className="h-[420px] w-full overflow-hidden rounded-card"
      />
      <div className="flex flex-wrap gap-4 text-caption text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3 w-4 rounded-sm border-2" style={{ borderColor: color(tokens.alert.official, dark) }} />
          Live: an official warning in force
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-3 w-4 rounded-sm border-2 border-dashed" style={{ borderColor: color(tokens.alert.drill, dark) }} />
          Drill: a drill or replay, never sent to real accounts
        </span>
        <span>Click an area for its name and end time.</span>
      </div>
      {rows.length > 0 && (
        <ul aria-label="Weather warnings in force" className="divide-y divide-border rounded-card border border-border">
          {rows.map((row) => (
            <li key={row.id} className="flex items-stretch gap-3 px-3 py-2">
              <span
                aria-hidden
                className="w-1 shrink-0 rounded-full"
                style={{ background: color(row.test ? tokens.alert.drill : tokens.alert.official, dark) }}
              />
              <span className="text-body">
                <strong className="font-semibold">{row.label}</strong> · {row.title} · {row.until}
                <span className="block text-caption text-muted-foreground">From {row.from}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-caption text-muted-foreground">
        Areas come from the National Weather Service warning itself. Students and parents see the same
        areas on the Weather layer in the app; real accounts never see drills.
      </p>
    </div>
  );
}
