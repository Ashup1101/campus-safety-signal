import { useCallback, useEffect, useRef, useState } from "react";
import { OFFLINE_AFTER_MS, afterClose, connectionState, reconnectDelay, sessionCheckOf, type SessionCheck } from "./connection";
import { Outbox } from "./outbox";

const newId = () => `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
import { IU, withDefaults, type Campus } from "./shared/campus";
import type { Account, ClientMessage, ServerMessage } from "./shared/api";

// The iPhone Simulator shares the Mac's network. The demo server listens on 127.0.0.1 only, and the
// Simulator can resolve "localhost" to IPv6 (::1), where nothing answers, so use the IPv4 address.
export const SERVER = process.env.EXPO_PUBLIC_DEMO_SERVER ?? "http://127.0.0.1:8100";

export interface Session {
  token: string;
  account: Account;
}

export async function login(accountId: string): Promise<Session> {
  const response = await fetch(`${SERVER}/api/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ account_id: accountId }),
  });
  if (!response.ok) throw new Error(`login ${response.status}`);
  return (await response.json()) as Session;
}

let campusRequest: Promise<Campus> | null = null;

/** The campus from the server's campus config (public, shown before sign-in), fetched once. */
export function fetchCampus(): Promise<Campus> {
  campusRequest ??= fetch(`${SERVER}/api/campus`)
    .then((response) => (response.ok ? response.json() : null))
    .then(withDefaults)
    .catch(() => IU); // an older or stopped server: keep IU's look and words
  return campusRequest;
}

/** The campus for rendering: IU's values first, the server's once they arrive. */
export function useCampus(): Campus {
  const [campus, setCampus] = useState<Campus>(IU);
  useEffect(() => {
    let live = true;
    fetchCampus().then((found) => live && setCampus(found));
    return () => {
      live = false;
    };
  }, []);
  return campus;
}

async function post(path: string, body: unknown): Promise<Response> {
  return fetch(`${SERVER}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// Sign-up and sign-in send a one-time link to the account's mailbox; the link signs in once.
export async function signUp(email: string, role: "student" | "parent", name: string): Promise<string | null> {
  const response = await post("/api/signup", { email, role, display_name: name });
  if (response.status === 202) return null;
  if (response.status === 409) return "An account already uses this email. Ask for a sign-in link instead.";
  return "Check the email and the name (1 to 40 characters).";
}

export async function requestLink(email: string): Promise<string | null> {
  const response = await post("/api/signin", { email });
  return response.status === 429 ? "Too many links this hour. Try again later." : null;
}

export async function signInWithLink(link: string): Promise<Session> {
  const token = link.trim().split("/magic/").pop()?.split(/[\s?#]/)[0] ?? "";
  const response = await fetch(`${SERVER}/api/magic/${encodeURIComponent(token)}`);
  if (!response.ok) throw new Error("This sign-in link is not valid any more. Ask for a new one.");
  return (await response.json()) as Session;
}

export async function api<T>(path: string, token: string): Promise<T> {
  const response = await fetch(`${SERVER}${path}`, { headers: { Authorization: `Bearer ${token}` } });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return (await response.json()) as T;
}

export async function apiSend(
  path: string,
  token: string,
  method: "POST" | "PUT" | "DELETE",
  body?: unknown,
): Promise<Response> {
  return fetch(`${SERVER}${path}`, {
    method,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

/** Whether the server still knows this sign-in (connection.ts sessionCheckOf). */
export async function sessionCheck(token: string): Promise<SessionCheck> {
  try {
    const response = await fetch(`${SERVER}/api/session`, { headers: { Authorization: `Bearer ${token}` } });
    return sessionCheckOf(response.status);
  } catch {
    return sessionCheckOf(null); // no answer: not a reason to sign out
  }
}

type Send = (message: ClientMessage) => void;

/** onEnded: called once, instead of retrying, when a refused socket turns out to be an ended
 *  sign-in (demo mode; Supabase ends its own sessions). Without it the socket only retries. */
export function useSocket(
  token: string,
  onMessage: (message: ServerMessage, send: Send) => void,
  onEnded?: () => void,
) {
  const handler = useRef(onMessage);
  const ended = useRef(onEnded);
  const socket = useRef<WebSocket | null>(null);
  const [connected, setConnected] = useState(false);
  // Reconnecting for the first 3 s after a drop, then Offline (connection.ts); retries back off.
  const [lostAt, setLostAt] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (lostAt === null) return;
    const timer = setTimeout(() => setNow(Date.now()), OFFLINE_AFTER_MS);
    return () => clearTimeout(timer);
  }, [lostAt]);
  // Answers tapped while offline wait here (memory only) and go out once on reconnect (outbox.ts).
  const outbox = useRef(new Outbox<ClientMessage>(newId)).current;
  const send = useCallback<Send>(
    (message) => {
      const ready = outbox.prepare(message);
      if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(ready));
      else if (outbox.queueable(ready)) outbox.hold(ready);
    },
    [outbox],
  );
  useEffect(() => {
    handler.current = onMessage;
    ended.current = onEnded;
  });
  useEffect(() => {
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    const open = () => {
      const ws = new WebSocket(`${SERVER.replace(/^http/, "ws")}/ws?token=${encodeURIComponent(token)}`);
      let opened = false;
      socket.current = ws;
      ws.onopen = () => {
        opened = true;
        attempt = 0;
        setConnected(true);
        setLostAt(null);
        for (const held of outbox.drain()) ws.send(JSON.stringify(held));
      };
      ws.onmessage = (event) => handler.current(JSON.parse(String(event.data)) as ServerMessage, send);
      ws.onclose = () => {
        setConnected(false);
        setLostAt((at) => at ?? Date.now());
        if (closed) return;
        const later = () => {
          if (!closed) retry = setTimeout(open, reconnectDelay(attempt++));
        };
        if (!ended.current || afterClose(opened) === "retry") return later();
        void sessionCheck(token).then((check) => {
          if (closed) return;
          if (afterClose(opened, check) !== "sign_out") return later();
          closed = true;
          ended.current?.();
        });
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, [token, send, outbox]);
  const status = connectionState({ connected, lostAt, now });
  return { send, connected, status };
}
