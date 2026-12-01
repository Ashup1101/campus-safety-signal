// Connection state (v21): after the socket drops the app says "Reconnecting" for 3 s, then "Offline"
// until it is back; retries wait 1, 2, 4, 8 s, then every 15 s. Pure, so node --test checks it.
export type ConnectionState = "online" | "reconnecting" | "offline";

export const OFFLINE_AFTER_MS = 3000;
const MAX_DELAY_MS = 15000;

export function connectionState({
  connected,
  lostAt,
  now,
}: {
  connected: boolean;
  lostAt: number | null;
  now: number;
}): ConnectionState {
  if (connected) return "online";
  if (lostAt === null || now - lostAt < OFFLINE_AFTER_MS) return "reconnecting";
  return "offline";
}

/** Wait before reconnect attempt n (0-based). */
export function reconnectDelay(attempt: number): number {
  return Math.min(1000 * 2 ** attempt, MAX_DELAY_MS);
}
