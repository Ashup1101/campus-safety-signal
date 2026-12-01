// Settings → Notifications: which kinds of messages reach this phone as a push. The kinds match
// the server's NOTIFICATION_KINDS (pytest checks). Turning emergency alerts off asks first. Notes
// are never pushed; their switch shows or hides them under the alert pop-up. Pure, so node --test
// checks it.
export type NotificationKind = "emergency" | "weather" | "drill" | "notes" | "briefings";
export type NotificationPrefs = Record<NotificationKind, boolean>;

export interface Choice {
  kind: NotificationKind;
  title: string;
  detail: string;
}

export function choices(institution: string): Choice[] {
  return [
    {
      kind: "emergency",
      title: "Emergency alerts",
      detail: `Official ${institution} alerts and their updates. Strongly recommended.`,
    },
    { kind: "weather", title: "Severe weather", detail: "Tornado and storm warnings from official sources." },
    { kind: "drill", title: "Drills and tests", detail: "Practice alerts and test messages." },
    {
      kind: "notes",
      title: "Notes from students nearby",
      detail: "Show or hide these notes under the alert pop-up. They are never sent as a push.",
    },
    { kind: "briefings", title: "Briefings", detail: "Short summaries of recent activity, when you signed up for them." },
  ];
}

export const ALL_ON: NotificationPrefs = { emergency: true, weather: true, drill: true, notes: true, briefings: true };

export const EMERGENCY_OFF = {
  title: "Turn off emergency alerts?",
  message:
    "You will not get a push when an official alert is sent. Alerts still show when the app is open.",
  keep: "Keep them on",
  off: "Turn off",
};

/** Only turning emergency alerts off needs a second tap. */
export function needsConfirm(kind: NotificationKind, value: boolean): boolean {
  return kind === "emergency" && !value;
}

/** A server answer over the defaults: unknown kinds dropped, missing kinds on. */
export function prefsFrom(found: unknown): NotificationPrefs {
  const f = (found && typeof found === "object" ? found : {}) as Record<string, unknown>;
  const kinds = Object.keys(ALL_ON) as NotificationKind[];
  return Object.fromEntries(kinds.map((k) => [k, typeof f[k] === "boolean" ? f[k] : true])) as NotificationPrefs;
}
