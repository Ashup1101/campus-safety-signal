"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { Account, ClientMessage, ServerMessage } from "@/shared/api";
import tokens from "@/shared/tokens.json";
import { IU, withDefaults, type Campus } from "@/shared/campus";

export const SERVER = process.env.NEXT_PUBLIC_DEMO_SERVER ?? "http://127.0.0.1:8100";

export interface Session {
  token: string;
  account: Account;
}

export async function api<T>(path: string, token: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${SERVER}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return (await response.json()) as T;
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

// The console signs in with an emailed one-time link, or the demo console test account.
export async function signInWithLink(link: string): Promise<Session> {
  const token = link.trim().split("/magic/").pop()?.split(/[\s?#]/)[0] ?? "";
  const response = await fetch(`${SERVER}/api/magic/${encodeURIComponent(token)}`);
  if (!response.ok) throw new Error("This sign-in link is not valid any more. Ask for a new one.");
  return (await response.json()) as Session;
}

export async function demoLogin(accountId: string): Promise<Session> {
  const response = await fetch(`${SERVER}/api/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ account_id: accountId }),
  });
  if (!response.ok) throw new Error("The demo server is not running. Start it with `make demo`.");
  return (await response.json()) as Session;
}

// Demo logins only: every demo account is a test account on the local server.
export function useSession(accountId: string): { session: Session | null; error: string | null } {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    fetch(`${SERVER}/api/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ account_id: accountId }),
    })
      .then((r) => (r.ok ? (r.json() as Promise<Session>) : Promise.reject(new Error(`${r.status}`))))
      .then(
        (s) => live && setSession(s),
        () => live && setError("The demo server is not running. Start it with `make demo`."),
      );
    return () => {
      live = false;
    };
  }, [accountId]);
  return { session, error };
}

type Send = (message: ClientMessage) => void;

export function useSocket(
  token: string | undefined,
  onMessage: (message: ServerMessage, send: Send) => void,
) {
  const handler = useRef(onMessage);
  const socket = useRef<WebSocket | null>(null);
  const [connected, setConnected] = useState(false);
  const send = useCallback<Send>((message) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(message));
  }, []);
  useEffect(() => {
    handler.current = onMessage;
  });
  useEffect(() => {
    if (!token) return;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const open = () => {
      const ws = new WebSocket(`${SERVER.replace(/^http/, "ws")}/ws?token=${encodeURIComponent(token)}`);
      socket.current = ws;
      ws.onopen = () => setConnected(true);
      ws.onmessage = (event) => handler.current(JSON.parse(String(event.data)) as ServerMessage, send);
      ws.onclose = () => {
        setConnected(false);
        if (!closed) retry = setTimeout(open, 1500);
      };
    };
    open();
    return () => {
      closed = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, [token, send]);
  return { send, connected };
}

const DARK = "(prefers-color-scheme: dark)";

function subscribeDark(change: () => void) {
  const query = window.matchMedia(DARK);
  query.addEventListener("change", change);
  return () => query.removeEventListener("change", change);
}

export function useDark(): boolean {
  return useSyncExternalStore(
    subscribeDark,
    () => window.matchMedia(DARK).matches,
    () => false,
  );
}

type Colored = { light: string; dark: string };

export function color(entry: Colored, dark: boolean): string {
  return dark ? entry.dark : entry.light;
}

export { tokens };
