import type { Depot, Location, OptimizationResult } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

function authHeaders(): Record<string, string> {
  if (typeof window === "undefined") return {};
  const token = window.sessionStorage.getItem("routecraft_access_token");
  return token ? { Authorization: "Bearer " + token } : {};
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("Content-Type", "application/json");
  for (const [name, value] of Object.entries(authHeaders())) {
    headers.set(name, value);
  }
  const response = await fetch(API_BASE + path, {
    ...init,
    headers,
    cache: "no-store"
  });
  if (!response.ok) {
    let detail = "Request failed (" + response.status + ")";
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : detail;
    } catch {
      // Keep the HTTP status message when the server did not return JSON.
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export type AuthResponse = {
  access_token: string;
  token_type: string;
  user: { id: string; email: string };
};

export function login(email: string, password: string) {
  return request<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password })
  });
}

export function register(email: string, password: string) {
  return request<AuthResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password })
  });
}

export function getCurrentUser() {
  return request<{ id: string; email: string }>("/auth/me");
}

export type JobStatus = {
  id: string;
  status: "queued" | "processing" | "completed" | "failed";
  progress: number;
  graph_id?: string | null;
  error_message?: string | null;
};

export async function ensureGraph(locations: Location[]) {
  return request<{ status: string; graph_id?: string | null; job_id?: string | null; reused: boolean }>(
    "/graphs/ensure",
    {
      method: "POST",
      body: JSON.stringify({
        locations: locations.map(({ latitude, longitude }) => ({ latitude, longitude })),
        buffer_km: 5
      })
    }
  );
}

export function getIngestionJob(jobId: string) {
  return request<JobStatus>("/jobs/" + jobId);
}

export async function createOptimization(input: {
  graph_id: string;
  customers: Location[];
  depots: Depot[];
  vehicle_capacity: number;
  weights: { distance: number; time: number; cost: number };
  algorithm: "savings" | "nearest_neighbor";
}) {
  return request<JobStatus>("/optimizations", {
    method: "POST",
    body: JSON.stringify({
      graph_id: input.graph_id,
      customers: input.customers,
      depots: input.depots,
      fleet: { vehicle_capacity: input.vehicle_capacity },
      weights: input.weights,
      algorithm: input.algorithm
    })
  });
}

export function getOptimization(jobId: string) {
  return request<JobStatus & { result?: OptimizationResult | null }>("/optimizations/" + jobId);
}


export async function exportOptimization(jobId: string): Promise<Blob> {
  const response = await fetch(API_BASE + "/optimizations/" + jobId + "/export", {
    headers: authHeaders(),
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error("Could not export the route plan (" + response.status + ").");
  }
  return response.blob();
}
