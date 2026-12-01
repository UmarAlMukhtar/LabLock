export type User = { id: string; name: string; role: "student" | "supervisor" | "admin" };
export type Session = { user: User | null; mode: "local" | "aws" };
export type TraceStage = {
  stage: string;
  status: string;
  at: string;
  policy: string | null;
  mechanism: string;
  metadata: Record<string, unknown> | null;
  reason: string | null;
  duration_ms: number;
};
export type Receipt<T = unknown> = {
  ok: boolean;
  data: T | null;
  code: string;
  message: string;
  trace: TraceStage[];
  audit_id: string | null;
};
let cloudToken: { value: string; expiresAt: number } | null = null;

export function setCloudToken(token: string | null, expiresIn = 0) {
  cloudToken = token ? { value: token, expiresAt: Date.now() + expiresIn * 1000 } : null;
}

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

export async function request<T>(path: string, body?: unknown): Promise<T> {
  if (!path.startsWith("/api/")) throw new Error("Invalid API path");
  const headers = new Headers({ Accept: "application/json" });
  if (body !== undefined) headers.set("Content-Type", "application/json");
  if (cloudToken && cloudToken.expiresAt > Date.now()) {
    headers.set("Authorization", `Bearer ${cloudToken.value}`);
  }
  const result = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers,
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await result.json().catch(() => null);
  if (!result.ok || data === null) {
    const message = data?.message ?? data?.error?.message ?? (result.status === 401
      ? "Sign in to continue."
      : "LabLock could not complete this request.");
    throw new ApiError(result.status, typeof message === "string" ? message : "LabLock request failed.");
  }
  return data as T;
}

export const api = request;

export async function getSession(): Promise<Session> {
  try {
    return await request<Session>("/api/session");
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && process.env.NEXT_PUBLIC_COGNITO_DOMAIN) {
      return { user: null, mode: "aws" };
    }
    throw error;
  }
}

export function login(username: string, password: string) {
  return request<{ user?: User }>("/api/login", { username, password });
}

export async function logout(mode: Session["mode"]) {
  if (mode === "local") {
    await request("/api/logout", {});
  } else {
    setCloudToken(null);
    const domain = process.env.NEXT_PUBLIC_COGNITO_DOMAIN;
    const clientId = process.env.NEXT_PUBLIC_COGNITO_CLIENT_ID;
    if (domain && clientId) {
      const url = new URL("/logout", domain);
      url.search = new URLSearchParams({
        client_id: clientId,
        logout_uri: new URL("/login", location.origin).href,
      }).toString();
      location.assign(url.href);
    }
  }
}
