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

// Demo sign-ins live in the server's memory, so a server restart ends them. The phone cannot see
// why a socket was refused (React Native reports code 1006 with no status, same as no network), so
// after a handshake that never opened it asks GET /api/session; only an ended sign-in stops the
// retries, and the app signs out cleanly instead of retrying forever.
export type SessionCheck = "ok" | "ended" | "unknown";

export const SESSION_ENDED_NOTE = "You were signed out because the demo server restarted. Sign in again.";

/** GET /api/session's status as a check: 401 or 403 mean the server no longer knows this sign-in;
 *  anything else, or no answer (null), is never a reason to sign out. */
export function sessionCheckOf(status: number | null): SessionCheck {
  if (status === 401 || status === 403) return "ended";
  return status !== null && status >= 200 && status < 300 ? "ok" : "unknown";
}

/** After the socket closes: a drop of an open socket retries (the sign-in worked a moment ago); a
 *  handshake that never opened checks the sign-in first, then retries unless it ended. */
export function afterClose(opened: boolean, check?: SessionCheck): "retry" | "check" | "sign_out" {
  if (opened) return "retry";
  if (check === undefined) return "check";
  return check === "ended" ? "sign_out" : "retry";
}
