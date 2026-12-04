// The summary strip above the map (Scoreboard): busiest street, live alerts, last alert. Until the
// map and alerts load, an empty value would read "Quiet" / "Nothing live": a false all-clear. So it
// says checking or couldn't check instead, the same three states as a map layer (LayerLoad). What is
// known still shows: a live alert that came over the socket is never hidden. Pure, for node --test.
import type { LayerLoad } from "./mapLayers";
import type { Level, Tonight } from "./shared/api";
import type { LoadPhase } from "./viewState";

export interface Cell {
  label: string;
  value: string;
  note: string;
  known: boolean;
}

export const UNKNOWN = "—";
export const CHECKING = "Checking…";
export const COULD_NOT_CHECK = "Couldn't check";
export const NOT_ALL_CLEAR = "Couldn't check the map and alerts right now, so this is not an all-clear.";

/** The first load of the map and alerts as a layer load: a failed refresh keeps the last data. */
export function loadOf(phase: LoadPhase): LayerLoad {
  return phase === "done" ? "ok" : phase === "loading" ? "loading" : "error";
}

export function ago(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  if (minutes < 48 * 60) return `${Math.round(minutes / 60)} h`;
  return `${Math.round(minutes / 1440)} d`;
}

export function scoreboardCells(
  tonight: Tonight,
  windowLabel: string,
  load: LayerLoad,
  levelLabel: (level: Level) => string,
): Cell[] {
  const unknown = { value: UNKNOWN, note: load === "loading" ? CHECKING : COULD_NOT_CHECK, known: false };
  const loaded = load === "ok";
  const busiest = tonight.top
    ? { value: levelLabel(tonight.top.level), note: tonight.top.name, known: true }
    : loaded
      ? { value: levelLabel("quiet"), note: "No busy streets", known: true }
      : unknown;
  const live =
    tonight.live > 0
      ? { value: String(tonight.live), note: "Alert in progress", known: true }
      : loaded
        ? { value: "0", note: "Nothing live", known: true }
        : unknown;
  const last =
    tonight.lastMinutes !== null
      ? { value: ago(tonight.lastMinutes), note: "ago", known: true }
      : loaded
        ? { value: "None", note: "No alerts yet", known: true }
        : unknown;
  return [
    { label: `Busiest, ${windowLabel.toLowerCase()}`, ...busiest },
    { label: "Live alerts", ...live },
    { label: "Last alert", ...last },
  ];
}

/** What VoiceOver says for the strip: an unknown cell says only checking / couldn't check. */
export function scoreboardLabel(cells: Cell[], load: LayerLoad): string {
  const text = cells.map((c) => (c.known ? `${c.label}: ${c.value}, ${c.note}` : `${c.label}: ${c.note}`)).join(". ");
  return load === "error" && cells.some((c) => !c.known) ? `${text}. ${NOT_ALL_CLEAR}` : text;
}
