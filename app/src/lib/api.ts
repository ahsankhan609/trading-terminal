import { invoke, isTauri } from "@tauri-apps/api/core";

export type Health = {
  state: "connecting" | "connected" | "error";
  message: string;
  postgres: string | null;
  timescaledb: string | null;
  pgvector: string | null;
};

export type Settings = {
  timezone: string | null;
  accent: "amber" | "orange" | "green";
  font_size: number;
};

export type Instrument = {
  symbol: string;
  name: string;
  asset_class: "metal" | "energy" | "index" | "fx" | "rate";
  is_reference: boolean;
  price_decimals: number;
  aliases: string[];
};

export type Provider = {
  id: string;
  name: string;
  purpose: string;
  signup_url: string;
  enabled: boolean;
  configured: boolean;
  fields: { id: string; label: string; secret: boolean }[];
};

export type TestResult = { ok: boolean; message: string };

/** No answer yet: normal while Python starts. Any other error means waiting will not help. */
export class BackendUnreachable extends Error {
  message = "The backend is not responding.";
}

type Backend = { url: string; token: string };

/** The desktop shell picks the port and token. In a plain browser they come from scripts/dev-browser.ps1. */
async function locateBackend(): Promise<Backend> {
  if (isTauri()) return invoke<Backend>("backend");
  const { VITE_API_URL: url, VITE_API_TOKEN: token } = import.meta.env;
  if (!url || !token) throw new Error("Open Macro Terminal as the desktop app, not in a browser.");
  return { url, token };
}

let backend: Promise<Backend> | undefined;

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  backend ??= locateBackend();
  let target: Backend;
  try {
    target = await backend;
  } catch (error) {
    backend = undefined;
    throw error instanceof Error ? error : new Error(String(error));
  }

  let response: Response;
  try {
    response = await fetch(target.url + path, {
      method,
      headers: { "X-MT-Token": target.token, ...(body !== undefined && { "Content-Type": "application/json" }) },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(30_000),
    });
  } catch {
    backend = undefined; // ask the shell again: it knows if the backend process has stopped
    throw new BackendUnreachable();
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof data?.detail === "string" ? data.detail : `Request failed (HTTP ${response.status}).`);
  }
  return data as T;
}

export const api = {
  health: () => request<Health>("GET", "/health"),
  instruments: () => request<Instrument[]>("GET", "/instruments"),
  settings: () => request<Settings>("GET", "/settings"),
  saveSettings: (changes: Partial<Settings>) => request<Settings>("PUT", "/settings", changes),
  providers: () => request<Provider[]>("GET", "/credentials"),
  saveKey: (id: string, values: Record<string, string>) => request<Provider>("PUT", `/credentials/${id}`, values),
  deleteKey: (id: string) => request<Provider>("DELETE", `/credentials/${id}`),
  testKey: (id: string) => request<TestResult>("POST", `/credentials/${id}/test`),
  checkMt5: () => request<TestResult>("POST", "/mt5/check"),
};
