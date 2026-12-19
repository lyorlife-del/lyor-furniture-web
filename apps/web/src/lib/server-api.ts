import "server-only";
import { ApiError } from "./api";

const identityEndpoint = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity";
const refreshBeforeMs = 60_000;

let identity: { token: string; expiresAt: number } | undefined;
let refresh: Promise<string> | undefined;
const odooDetails = new Map<string, { etag: string; body: string }>();
const maxDetails = 128;
const maxDetailBytes = 64 * 1024;

async function requestIdentity(audience: string): Promise<string> {
  const endpoint = new URL(identityEndpoint);
  endpoint.searchParams.set("audience", audience);
  const response = await fetch(endpoint, {
    headers: { "Metadata-Flavor": "Google" },
    cache: "no-store",
    redirect: "error",
    signal: AbortSignal.timeout(3000),
  });
  if (!response.ok) throw new Error("Cloud Run identity is unavailable");

  const token = (await response.text()).trim();
  const payload = token.split(".")[1];
  if (!payload) throw new Error("Cloud Run returned an invalid identity token");
  const { exp, aud } = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
  if (aud !== audience || typeof exp !== "number" || exp * 1000 <= Date.now()) {
    throw new Error("Cloud Run returned an invalid identity token");
  }
  identity = { token, expiresAt: exp * 1000 };
  return token;
}

export async function fetchMarketplace(path: string, init: RequestInit = {}): Promise<Response> {
  const target = (process.env.API_URL ?? "http://127.0.0.1:4000/api/v1") + "/" + path;
  const headers = new Headers(init.headers);
  const proxySecret = process.env.LYOR_STAGING_PROXY_SECRET;
  if (proxySecret) headers.set("X-LYOR-Staging-Proxy", proxySecret);

  const audience = process.env.LYOR_CLOUD_RUN_API_AUDIENCE;
  if (audience) {
    if (!audience.startsWith("https://") || new URL(target).origin !== audience) {
      throw new Error("The marketplace URL must match the Cloud Run API audience");
    }
    const token = identity && identity.expiresAt > Date.now() + refreshBeforeMs
      ? identity.token
      : await (refresh ??= requestIdentity(audience).finally(() => { refresh = undefined; }));
    headers.set("X-Serverless-Authorization", `Bearer ${token}`);
    init = { ...init, redirect: "error" };
  }

  return fetch(target, { ...init, headers, cache: "no-store" });
}

export async function serverApi<T>(path: string, headers?: Record<string, string>): Promise<T> {
  if (process.env.ODOO_CATALOGUE_ENABLED === "true" && !headers && /^products\/odoo-live-[1-9]\d*$/.test(path)) {
    return revalidateOdooDetail<T>(path);
  }
  const response = await fetchMarketplace(path, { headers, signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new ApiError("The catalog is temporarily unavailable", response.status);
  return response.json() as Promise<T>;
}

async function revalidateOdooDetail<T>(path: string): Promise<T> {
  const cached = odooDetails.get(path);
  const response = await fetchMarketplace(path, {
    headers: cached ? { "If-None-Match": cached.etag } : undefined,
    signal: AbortSignal.timeout(5000),
  });
  if (response.status === 304 && cached) return JSON.parse(cached.body) as T;
  odooDetails.delete(path);
  if (!response.ok) throw new ApiError("The catalog is temporarily unavailable", response.status);
  const body = await response.text();
  const data = JSON.parse(body) as T;
  const etag = response.headers.get("ETag");
  if (etag && Buffer.byteLength(body) <= maxDetailBytes) {
    if (odooDetails.size >= maxDetails) {
      const oldest = odooDetails.keys().next().value;
      if (oldest) odooDetails.delete(oldest);
    }
    odooDetails.set(path, { etag, body });
  }
  return data;
}
