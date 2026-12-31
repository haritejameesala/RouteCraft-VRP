"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Database,
  DollarSign,
  MapPin,
  Plus,
  Route,
  Truck,
  X
} from "lucide-react";
import { createOptimization, ensureGraph, exportOptimization, getCurrentUser, getIngestionJob, getOptimization, login, register } from "@/lib/api";
import type { Depot, Location, OptimizationResult } from "@/lib/types";

const RouteMap = dynamic(() => import("@/components/route-map"), {
  ssr: false,
  loading: () => <div className="flex h-full items-center justify-center bg-[#e7ebe6] text-sm text-[#6f7a72]">Loading map…</div>
});

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const format = (value: number, digits = 1) => value.toLocaleString(undefined, { maximumFractionDigits: digits });

type Stage = "idle" | "ingesting" | "optimizing" | "complete" | "failed";

export default function HomePage() {
  const [depots, setDepots] = useState<Depot[]>([]);
  const [customers, setCustomers] = useState<Location[]>([]);
  const [placementMode, setPlacementMode] = useState<"depot" | "customer" | null>(null);
  const [capacity, setCapacity] = useState(25);
  const [algorithm, setAlgorithm] = useState<"savings" | "nearest_neighbor">("savings");
  const [weights, setWeights] = useState({ distance: 40, time: 35, cost: 25 });
  const [stage, setStage] = useState<Stage>("idle");
  const [progress, setProgress] = useState(0);
  const [statusText, setStatusText] = useState("Place a depot and customers to begin.");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<OptimizationResult | null>(null);
  const [resultJobId, setResultJobId] = useState<string | null>(null);
  const [exportBusy, setExportBusy] = useState(false);
  const [authReady, setAuthReady] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  useEffect(() => {
    const token = window.sessionStorage.getItem("routecraft_access_token");
    if (!token) {
      setAuthReady(true);
      return;
    }
    getCurrentUser()
      .then(() => setAuthenticated(true))
      .catch(() => window.sessionStorage.removeItem("routecraft_access_token"))
      .finally(() => setAuthReady(true));
  }, []);

  const allLocations = useMemo(() => [...depots, ...customers], [depots, customers]);
  const routeRows = result?.routes ?? [];
  const busy = stage === "ingesting" || stage === "optimizing";

  async function submitAuth(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setAuthBusy(true);
    setAuthError(null);
    try {
      const response = authMode === "login"
        ? await login(email, password)
        : await register(email, password);
      window.sessionStorage.setItem("routecraft_access_token", response.access_token);
      setAuthenticated(true);
    } catch (cause) {
      setAuthError(cause instanceof Error ? cause.message : "Authentication failed.");
    } finally {
      setAuthBusy(false);
    }
  }

  async function downloadCsv() {
    if (!resultJobId) return;
    setExportBusy(true);
    try {
      const blob = await exportOptimization(resultJobId);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "routecraft-plan.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "CSV export failed.");
    } finally {
      setExportBusy(false);
    }
  }

  function signOut() {
    window.sessionStorage.removeItem("routecraft_access_token");
    setAuthenticated(false);
    setResult(null);
  }

  function nextId() {
    return Math.max(0, ...allLocations.map((item) => item.id)) + 1;
  }

  function addLocation(latitude: number, longitude: number) {
    const id = nextId();
    if (placementMode === "depot") {
      setDepots((current) => [...current, {
        id,
        name: "Depot " + (current.length + 1),
        latitude,
        longitude,
        demand: 0,
        dedicated_vehicles: 2,
        max_adhoc_vehicles: 1
      }]);
    } else if (placementMode === "customer") {
      setCustomers((current) => [...current, {
        id,
        name: "Customer " + (current.length + 1),
        latitude,
        longitude,
        demand: 5
      }]);
    }
    setResult(null);
    setPlacementMode(null);
  }

  function updateDepot(id: number, patch: Partial<Depot>) {
    setDepots((current) => current.map((item) => item.id === id ? { ...item, ...patch } : item));
    setResult(null);
  }

  function updateCustomer(id: number, patch: Partial<Location>) {
    setCustomers((current) => current.map((item) => item.id === id ? { ...item, ...patch } : item));
    setResult(null);
  }

  async function pollIngestion(jobId: string): Promise<string> {
    for (let attempt = 0; attempt < 1800; attempt += 1) {
      const job = await getIngestionJob(jobId);
      setProgress(Math.max(5, job.progress));
      if (job.status === "completed" && job.graph_id) return job.graph_id;
      if (job.status === "failed") throw new Error(job.error_message || "Road-data ingestion failed.");
      await wait(2000);
    }
    throw new Error("Road-data ingestion timed out. Check the job status and worker logs.");
  }

  async function pollOptimization(jobId: string): Promise<OptimizationResult> {
    for (let attempt = 0; attempt < 900; attempt += 1) {
      const job = await getOptimization(jobId);
      setProgress(Math.max(10, job.progress));
      if (job.status === "completed" && job.result) return job.result;
      if (job.status === "failed") throw new Error(job.error_message || "Route optimization failed.");
      await wait(1500);
    }
    throw new Error("Optimization timed out. Check the job status and worker logs.");
  }

  async function optimize() {
    if (depots.length === 0 || customers.length === 0) {
      setError("Add at least one depot and one customer before optimizing.");
      return;
    }
    setError(null);
    setResult(null);
    setProgress(0);
    try {
      setStage("ingesting");
      setStatusText("Resolving the required OpenStreetMap road data…");
      const graph = await ensureGraph(allLocations);
      let graphId = graph.graph_id ?? null;
      if (!graphId && graph.job_id) {
        setStatusText("Preparing regional road graph. A new area may take a few minutes…");
        graphId = await pollIngestion(graph.job_id);
      }
      if (!graphId) throw new Error("The graph service did not return a graph ID.");

      setStage("optimizing");
      setProgress(10);
      setStatusText("Running the C++ multi-depot optimizer…");
      const total = weights.distance + weights.time + weights.cost;
      const normalized = total > 0
        ? { distance: weights.distance / total, time: weights.time / total, cost: weights.cost / total }
        : { distance: 1, time: 0, cost: 0 };
      const optimization = await createOptimization({
        graph_id: graphId,
        customers,
        depots,
        vehicle_capacity: capacity,
        weights: normalized,
        algorithm
      });
      setResultJobId(optimization.id);
      const optimized = await pollOptimization(optimization.id);
      setResult(optimized);
      setStage("complete");
      setProgress(100);
      setStatusText(graph.reused ? "Existing road graph reused · optimization complete." : "Road graph ready · optimization complete.");
    } catch (cause) {
      setStage("failed");
      setError(cause instanceof Error ? cause.message : "An unexpected error occurred.");
      setStatusText("The operation could not be completed.");
    }
  }

  function routeTier(tier: number) {
    if (tier === 0) return "Dedicated";
    if (tier === 1) return "Ad-hoc";
    return "Virtual";
  }

  function customerName(id: number) {
    return customers.find((item) => item.id === id)?.name ?? ("Customer " + id);
  }

  function depotName(id: number) {
    return depots.find((item) => item.id === id)?.name ?? ("Depot " + id);
  }

  if (!authReady) {
    return <main className="grid min-h-screen place-items-center bg-[#f5f4ef] text-sm text-[#66756a]">Loading RouteCraft…</main>;
  }

  if (!authenticated) {
    return (
      <main className="grid min-h-screen place-items-center bg-[#f5f4ef] px-4 text-[#17231d]">
        <div className="w-full max-w-[420px] rounded-2xl border border-[#dfe3dc] bg-white p-7 shadow-panel">
          <div className="mb-6 flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-lg bg-[#244536] text-xl font-bold text-white">R</div>
            <div><div className="text-sm font-bold tracking-[0.13em] text-[#244536]">ROUTECRAFT</div><div className="text-[10px] tracking-[0.12em] text-[#78847b]">ROUTING INTELLIGENCE</div></div>
          </div>
          <h1 className="text-2xl font-semibold">{authMode === "login" ? "Sign in" : "Create your account"}</h1>
          <p className="mt-1 text-sm text-[#778279]">Access your route plans and optimization jobs.</p>
          <form className="mt-6 space-y-3" onSubmit={submitAuth}>
            <label className="block text-xs font-medium text-[#66756a]">Email address
              <input className="field mt-1" type="email" autoComplete="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
            </label>
            <label className="block text-xs font-medium text-[#66756a]">Password
              <input className="field mt-1" type="password" autoComplete={authMode === "login" ? "current-password" : "new-password"} minLength={authMode === "register" ? 12 : 1} required value={password} onChange={(event) => setPassword(event.target.value)} />
            </label>
            {authMode === "register" && <p className="text-[11px] text-[#8a958c]">Use at least 12 characters.</p>}
            {authError && <p className="text-xs text-[#a34d42]">{authError}</p>}
            <button className="btn-primary mt-2 w-full" type="submit" disabled={authBusy}>{authBusy ? "Please wait…" : authMode === "login" ? "Sign in" : "Create account"}</button>
          </form>
          <button className="mt-4 w-full text-xs font-semibold text-[#45664f]" onClick={() => { setAuthMode(authMode === "login" ? "register" : "login"); setAuthError(null); }}>
            {authMode === "login" ? "New to RouteCraft? Create an account" : "Already have an account? Sign in"}
          </button>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-[#f5f4ef] text-[#17231d]">
      <header className="flex h-[68px] items-center justify-between border-b border-[#dfe3dc] bg-white px-6">
        <div className="flex items-center gap-3">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-[#244536] text-lg font-bold text-white">R</div>
          <div>
            <div className="text-[15px] font-bold tracking-[0.13em] text-[#244536]">ROUTECRAFT</div>
            <div className="text-[10px] font-semibold tracking-[0.12em] text-[#78847b]">ROUTING INTELLIGENCE</div>
          </div>
        </div>
        <div className="hidden items-center gap-2 text-xs text-[#68766c] sm:flex">
          <span className="h-2 w-2 rounded-full bg-[#4f8a63]" />
          C++17 engine · Automatic OSM data
        </div>
        <div className="flex items-center gap-3">
          <div className="rounded-full border border-[#dfe3dc] px-3 py-1.5 text-xs font-medium text-[#536257]">Web edition</div>
          <button className="text-xs font-semibold text-[#66756a] hover:text-[#244536]" onClick={signOut}>Sign out</button>
        </div>
      </header>

      <div className="grid min-h-[calc(100vh-68px)] grid-cols-1 xl:grid-cols-[390px_minmax(0,1fr)]">
        <aside className="z-10 flex max-h-[calc(100vh-68px)] flex-col overflow-y-auto border-r border-[#dfe3dc] bg-[#fbfaf7]">
          <div className="border-b border-[#e5e8e2] px-5 py-5">
            <div className="text-[11px] font-bold tracking-[0.13em] text-[#8b958d]">PLANNING WORKSPACE</div>
            <h1 className="mt-1 text-[22px] font-semibold tracking-tight">Build a delivery plan</h1>
            <p className="mt-1 text-sm leading-5 text-[#758077]">Place locations, configure each depot’s fleet and optimize across the road network.</p>
          </div>

          <section className="border-b border-[#e5e8e2] px-5 py-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-xs font-bold tracking-[0.1em] text-[#68766c]">01 · LOCATIONS</h2>
              <span className="text-xs text-[#8b958d]">{depots.length} depots · {customers.length} customers</span>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button className="btn-secondary flex items-center justify-center gap-2 text-sm" aria-pressed={placementMode === "depot"} onClick={() => setPlacementMode(placementMode === "depot" ? null : "depot")}>
                <Plus size={15} /> Add depot
              </button>
              <button className="btn-secondary flex items-center justify-center gap-2 text-sm" aria-pressed={placementMode === "customer"} onClick={() => setPlacementMode(placementMode === "customer" ? null : "customer")}>
                <Plus size={15} /> Add customer
              </button>
            </div>
            {placementMode && <p className="mt-2 rounded-md bg-[#edf2ed] px-3 py-2 text-xs text-[#385944]">Click anywhere on the map to place a {placementMode}.</p>}

            <div className="mt-4 space-y-3">
              {depots.map((depot) => (
                <div key={depot.id} className="rounded-lg border border-[#dce4dc] bg-white p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[11px] font-bold tracking-[0.08em] text-[#315842]">DEPOT · {depot.id}</span>
                    <button aria-label={"Remove " + depot.name} className="text-[#98a29a] hover:text-[#a34d42]" onClick={() => { setDepots((current) => current.filter((item) => item.id !== depot.id)); setResult(null); }}><X size={15} /></button>
                  </div>
                  <input className="field mb-2 text-sm" value={depot.name} onChange={(event) => updateDepot(depot.id, { name: event.target.value })} aria-label="Depot name" />
                  <div className="grid grid-cols-2 gap-2">
                    <label className="text-[11px] text-[#778279]">Dedicated vehicles<input className="field mt-1 text-sm" type="number" min={0} value={depot.dedicated_vehicles} onChange={(event) => updateDepot(depot.id, { dedicated_vehicles: Math.max(0, Number(event.target.value) || 0) })} /></label>
                    <label className="text-[11px] text-[#778279]">Ad-hoc limit<input className="field mt-1 text-sm" type="number" min={0} value={depot.max_adhoc_vehicles} onChange={(event) => updateDepot(depot.id, { max_adhoc_vehicles: Math.max(0, Number(event.target.value) || 0) })} /></label>
                  </div>
                  <div className="mt-2 text-[11px] text-[#98a29a]">{depot.latitude.toFixed(5)}, {depot.longitude.toFixed(5)}</div>
                </div>
              ))}
              {customers.map((customer) => (
                <div key={customer.id} className="rounded-lg border border-[#e6e1d5] bg-white p-3">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-[11px] font-bold tracking-[0.08em] text-[#9b7137]">CUSTOMER · {customer.id}</span>
                    <button aria-label={"Remove " + customer.name} className="text-[#98a29a] hover:text-[#a34d42]" onClick={() => { setCustomers((current) => current.filter((item) => item.id !== customer.id)); setResult(null); }}><X size={15} /></button>
                  </div>
                  <div className="grid grid-cols-[1fr_88px] gap-2">
                    <input className="field text-sm" value={customer.name} onChange={(event) => updateCustomer(customer.id, { name: event.target.value })} aria-label="Customer name" />
                    <label className="text-[11px] text-[#778279]">Demand<input className="field mt-1 text-sm" type="number" min={0} value={customer.demand} onChange={(event) => updateCustomer(customer.id, { demand: Math.max(0, Number(event.target.value) || 0) })} /></label>
                  </div>
                  <div className="mt-2 text-[11px] text-[#98a29a]">{customer.latitude.toFixed(5)}, {customer.longitude.toFixed(5)}</div>
                </div>
              ))}
              {allLocations.length === 0 && <div className="rounded-lg border border-dashed border-[#d4dbd3] px-4 py-5 text-center text-xs leading-5 text-[#89948b]">No locations yet. Choose Add depot or Add customer, then click on the map.</div>}
            </div>
          </section>

          <section className="border-b border-[#e5e8e2] px-5 py-4">
            <h2 className="mb-3 text-xs font-bold tracking-[0.1em] text-[#68766c]">02 · SOLVER SETTINGS</h2>
            <div className="grid grid-cols-2 gap-3">
              <label className="text-xs text-[#778279]">Vehicle capacity<input className="field mt-1 text-sm" type="number" min={1} value={capacity} onChange={(event) => setCapacity(Math.max(1, Number(event.target.value) || 1))} /></label>
              <label className="text-xs text-[#778279]">Construction method<select className="field mt-1 text-sm" value={algorithm} onChange={(event) => setAlgorithm(event.target.value as typeof algorithm)}><option value="savings">Clarke–Wright savings</option><option value="nearest_neighbor">Nearest neighbor</option></select></label>
            </div>
            <div className="mt-4 space-y-3">
              {(["distance", "time", "cost"] as const).map((key) => (
                <label key={key} className="block text-xs text-[#778279]">
                  <span className="mb-1 flex justify-between capitalize"><span>{key === "time" ? "Travel time" : key === "cost" ? "Operating cost" : "Distance"}</span><span className="font-semibold text-[#3d5143]">{weights[key]}%</span></span>
                  <input className="w-full accent-[#315842]" type="range" min={0} max={100} value={weights[key]} onChange={(event) => setWeights((current) => ({ ...current, [key]: Number(event.target.value) }))} />
                </label>
              ))}
            </div>
          </section>

          <section className="mt-auto px-5 py-4">
            <button className="btn-primary flex w-full items-center justify-center gap-2" disabled={busy || depots.length === 0 || customers.length === 0} onClick={optimize}>
              <Route size={16} /> Optimize routes <ArrowRight size={16} />
            </button>
            <div className="mt-3 flex items-start gap-2 text-xs leading-5 text-[#7c887e]">
              <Database size={14} className="mt-0.5 shrink-0" />
              Road data is resolved automatically. New areas may require a regional PBF download and graph build.
            </div>
          </section>
        </aside>

        <section className="flex min-h-[640px] flex-col p-4 lg:p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-[11px] font-bold tracking-[0.13em] text-[#8b958d]">GEOGRAPHIC NETWORK</div>
              <div className="mt-1 text-sm font-semibold">Road-aware planning canvas</div>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-[#718075]">
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#244536]" /> Depot</span>
              <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#b17d35]" /> Customer</span>
              <span className="flex items-center gap-1.5"><span className="h-[3px] w-4 bg-[#3d6b8a]" /> Route</span>
            </div>
          </div>

          <div className="relative min-h-[420px] flex-1 overflow-hidden rounded-xl border border-[#d9dfd8] bg-[#e7ebe6] shadow-panel">
            <RouteMap depots={depots} customers={customers} routes={routeRows} placementMode={placementMode} onMapClick={addLocation} />
            {placementMode && <div className="pointer-events-none absolute left-1/2 top-4 z-[500] -translate-x-1/2 rounded-full border border-[#d8e2d9] bg-white/95 px-4 py-2 text-xs font-semibold text-[#315842] shadow">Click map to place {placementMode}</div>}
            <div className="absolute bottom-4 left-4 z-[500] rounded-lg border border-[#dce2dc] bg-white/95 px-3 py-2 text-[11px] text-[#69766c] shadow-sm">Map tiles are visual only · dashed routes indicate a straight-line fallback</div>
          </div>

          <div className="mt-3 rounded-xl border border-[#dfe3dc] bg-white px-4 py-3 shadow-sm">
            <div className="flex items-center gap-2 text-xs font-medium text-[#4e6154]">
              {stage === "complete" ? <CheckCircle2 size={15} className="text-[#4f8a63]" /> : stage === "failed" ? <CircleAlert size={15} className="text-[#a34d42]" /> : busy ? <Activity size={15} className="animate-pulse text-[#b17d35]" /> : <Clock3 size={15} className="text-[#8a958c]" />}
              <span>{statusText}</span>
              <span className="ml-auto tabular-nums text-[#8b958d]">{progress}%</span>
            </div>
            {busy && <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#edf0ec]"><div className="h-full rounded-full bg-[#557763] transition-all" style={{ width: progress + "%" }} /></div>}
            {error && <p className="mt-2 text-xs text-[#a34d42]">{error}</p>}
          </div>

          {result && (
            <div className="mt-4 rounded-xl border border-[#dfe3dc] bg-white p-4 shadow-sm">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div><div className="text-[11px] font-bold tracking-[0.12em] text-[#8b958d]">OPTIMIZATION RESULT</div><h2 className="mt-1 text-base font-semibold">Route plan summary</h2></div>
                <div className="flex items-center gap-2">
                  {result.has_virtual_routes && <span className="rounded-full bg-[#f7ece7] px-3 py-1 text-[11px] font-semibold text-[#9a5748]">Virtual fleet required</span>}
                  <button className="btn-secondary text-xs" onClick={downloadCsv} disabled={exportBusy}>{exportBusy ? "Preparing CSV…" : "Export CSV"}</button>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
                <Metric icon={<Route size={15} />} label="Routes" value={String(result.route_count)} />
                <Metric icon={<Truck size={15} />} label="Customers served" value={String(result.served_customers) + "/" + String(customers.length)} />
                <Metric icon={<MapPin size={15} />} label="Road distance" value={format(result.total_distance_km) + " km"} />
                <Metric icon={<Clock3 size={15} />} label="Estimated time" value={format(result.total_estimated_minutes) + " min"} />
                <Metric icon={<DollarSign size={15} />} label="Estimated cost" value={format(result.total_estimated_cost, 2)} />
              </div>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[620px] text-left text-xs">
                  <thead className="border-b border-[#e6eae5] text-[10px] font-bold uppercase tracking-[0.08em] text-[#849087]"><tr><th className="py-2">Route</th><th>Depot</th><th>Stops</th><th>Load</th><th>Fleet</th><th>Distance</th><th>Time</th><th>Cost</th></tr></thead>
                  <tbody>{result.routes.map((route, index) => <tr key={String(route.depot_id) + "-" + String(index)} className="border-b border-[#f0f2ef] text-[#435448]"><td className="py-3 font-semibold">R{index + 1}</td><td>{depotName(route.depot_id)}</td><td>{route.stop_ids.map(customerName).join(", ")}</td><td>{route.load}/{capacity}</td><td>{routeTier(route.fleet_tier)}</td><td>{format(route.distance_km) + " km"}</td><td>{format(route.travel_minutes) + " min"}</td><td>{format(route.estimated_cost, 2)}</td></tr>)}</tbody>
                </table>
              </div>
              <p className="mt-3 text-[11px] text-[#89948b]">Travel times and operating costs are estimates derived from OSM road tags and RouteCraft’s default cost model. They are not live traffic or actual operating costs.</p>
            </div>
          )}
        </section>
      </div>
    </main>
  );
}

function routeTier(tier: number) {
  if (tier === 0) return "Dedicated";
  if (tier === 1) return "Ad-hoc";
  return "Virtual";
}

function Metric({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[#e5e9e3] bg-[#fbfcfa] px-3 py-3">
      <div className="flex items-center gap-1.5 text-[10px] text-[#7f8a81]">{icon}{label}</div>
      <div className="mt-1 text-lg font-semibold tabular-nums text-[#244536]">{value}</div>
    </div>
  );
}
