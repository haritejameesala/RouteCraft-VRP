import type { Depot, Location, OptimizationResult } from "@/lib/types";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "") + "/api/v1";

function jobHeaders(jobId: string): Record<string, string> {
  if (typeof window === "undefined") return {};
  const token = window.sessionStorage.getItem("routecraft_job_" + jobId);
  return token ? { "X-Job-Access-Token": token } : {};
}

async function request<T>(path: string, init?: RequestInit, extraHeaders?: Record<string, string>): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  for (const [name, value] of Object.entries(extraHeaders ?? {})) headers.set(name, value);
  const response = await fetch(API_BASE + path, { ...init, headers, cache: "no-store" });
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

export type JobStatus = {
  id: string;
  status: "queued" | "processing" | "completed" | "failed";
  progress: number;
  graph_id?: string | null;
  error_message?: string | null;
  access_token?: string | null;
};

export async function ensureGraph(locations: Location[]) {
  const result = await request<{ status: string; graph_id?: string | null; job_id?: string | null; access_token?: string | null; reused: boolean }>(
    "/graphs/ensure",
    {
      method: "POST",
      body: JSON.stringify({
        locations: locations.map(({ latitude, longitude }) => ({ latitude, longitude })),
        buffer_km: 5
      })
    }
  );
  if (result.job_id && result.access_token && typeof window !== "undefined") {
    window.sessionStorage.setItem("routecraft_ingest_" + result.job_id, result.access_token);
  }
  return result;
}

export function getIngestionJob(jobId: string) {
  const token = typeof window !== "undefined" ? window.sessionStorage.getItem("routecraft_ingest_" + jobId) : null;
  return request<JobStatus>("/jobs/" + jobId, undefined, token ? { "X-Job-Access-Token": token } : {});
}

export async function createOptimization(input: {
  graph_id: string;
  customers: Location[];
  depots: Depot[];
  vehicle_capacity: number;
  weights: { distance: number; time: number; cost: number };
  algorithm: "savings" | "nearest_neighbor";
}) {
  const job = await request<JobStatus>("/optimizations", {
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
  if (job.access_token && typeof window !== "undefined") {
    window.sessionStorage.setItem("routecraft_job_" + job.id, job.access_token);
  }
  return job;
}

export function getOptimization(jobId: string) {
  return request<JobStatus & { result?: OptimizationResult | null }>(
    "/optimizations/" + jobId,
    undefined,
    jobHeaders(jobId)
  );
}

export async function exportOptimization(jobId: string): Promise<Blob> {
  const response = await fetch(API_BASE + "/optimizations/" + jobId + "/export", {
    headers: jobHeaders(jobId),
    cache: "no-store"
  });
  if (!response.ok) {
    throw new Error("Could not export the route plan (" + response.status + ").");
  }
  return response.blob();
}
