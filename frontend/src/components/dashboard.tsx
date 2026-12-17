"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { MapPanel } from "@/components/map-panel";

const fmt = (n: number) => new Intl.NumberFormat("en-IN", { maximumFractionDigits: 1 }).format(n || 0);

export function Dashboard() {
  const { user } = useAuth();
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState("");
  useEffect(() => { api("/dashboard").then(setData).catch((e) => setError(e.message)); }, []);
  if (error) return <div className="notice danger">{error}</div>;
  if (!data) return <div className="loading-panel">Loading current water data…</div>;
  const farmer = user?.role === "farmer" || data?.role === "farmer";
  const villageStress = Array.isArray(data?.village_stress) ? data.village_stress : [];
  return <>
    <div className="page-heading"><div><div className="eyebrow">WATER OPERATIONS / {farmer ? "FARMER OVERVIEW" : "CONTROL ROOM"}</div><h1>{farmer ? "My water allocation" : "Water situation overview"}</h1><p>{farmer ? `${data.village.name} · ${data.village.mandal}, ${data.village.district}` : "A connected view of supply, demand, and service status across the demonstration network."}</p></div><span className="live-stamp"><i /> Demo environment</span></div>
    <div className="notice demo-notice"><strong>Illustrative demonstration data.</strong> Locations, measurements, allocations, and network routes are not official AP statistics or operating instructions.</div>
    {farmer ? <div className="metric-grid farmer-metrics">
      <Metric label="Current allocation" value={`${fmt(data.allocation_mcm)} MCM`} sub="Current demonstration allocation" tone="blue" />
      <Metric label="Village demand" value={`${fmt(data.demand_mcm)} MCM`} sub={`Crop demand · ${data.village.crop} · ${data.village.stage.replaceAll("_", " ")}`} tone="green" />
      <Metric label="Unmet demand" value={`${fmt(data.deficit_mcm)} MCM`} sub="Demand less current allocation" tone="amber" />
      <Metric label="Reachable water" value={`${fmt(data.available_mcm)} MCM`} sub="Route capacity after illustrative losses" tone="slate" />
    </div> : <div className="metric-grid">
      <Metric label="Available release budget" value={`${fmt(data.available_water_mcm)} MCM`} sub={`${data.active_sources} demonstration sources · after reserves`} tone="blue" />
      <Metric label="Estimated crop demand" value={`${fmt(data.estimated_demand_mcm)} MCM`} sub="Configured crop and period assumptions" tone="green" />
      <Metric label="Supply gap" value={`${fmt(data.water_deficit_mcm)} MCM`} sub="Unmet demand after source and canal constraints" tone="amber" />
      <Metric label="Villages with a route" value={`${data.connected_villages} / ${data.total_villages}`} sub={`${data.districts_monitored} illustrative districts`} tone="slate" />
      <Metric label="Pending requests" value={String(data.pending_requests)} sub="Awaiting administrative review" tone="rose" />
      <Metric label="Sensor connectivity" value={`${data.sensors_online} / ${data.sensors_total}`} sub="Demo station heartbeat status" tone="blue" />
    </div>}
    <div className="overview-grid">
      <section className="panel map-panel"><div className="section-head"><div><div className="eyebrow">SPATIAL VIEW</div><h2>Connected water network</h2></div><Link className="text-link" href="/network">Open network ↗</Link></div><MapPanel /></section>
      <section className="panel stress-panel"><div className="section-head"><div><div className="eyebrow">ALLOCATION GAP</div><h2>{farmer ? "Demand and allocation" : "Village water stress"}</h2></div><span className="small-muted">% of demand unmet</span></div>
        {farmer ? <div className="farmer-allocation"><div className="allocation-number">{fmt(data.allocation_mcm)}<small> / {fmt(data.demand_mcm)} MCM</small></div><div className="progress"><span style={{ width: `${Math.min(100, 100 * data.allocation_mcm / Math.max(data.demand_mcm, 0.01))}%` }} /></div><div className="split-labels"><span>Allocated</span><span>{Math.round(data.allocation_mcm / Math.max(data.demand_mcm, .01) * 100)}% of demand</span></div><p className="muted-copy">Talk to the water assistant or submit a reallocation request with supporting evidence.</p><Link className="button primary" href="/requests">Review my requests</Link></div> : <div className="chart-box">{villageStress.length ? <ResponsiveContainer width="100%" height="100%"><BarChart data={villageStress} layout="vertical" margin={{ left: 12, right: 10, top: 4, bottom: 3 }}><CartesianGrid stroke="#e8edf0" horizontal={false} /><XAxis type="number" domain={[0, 100]} tickFormatter={(v) => `${v}%`} tickLine={false} axisLine={false} fontSize={11} /><YAxis type="category" dataKey="name" width={145} tickLine={false} axisLine={false} fontSize={11} /><Tooltip formatter={(v: any) => [`${v}%`, "Gap"]} /><Bar dataKey="stress_pct" radius={[0, 3, 3, 0]} barSize={18}>{villageStress.map((v: any) => <Cell key={v.village_id} fill={v.stress_pct > 55 ? "#bd5b46" : v.stress_pct > 30 ? "#bd8732" : "#397a54"} />)}</Bar></BarChart></ResponsiveContainer> : <div className="empty-inline">Village stress data is unavailable for this account. Refresh or contact an administrator.</div>}</div>}
      </section>
    </div>
    {!farmer && <div className="lower-grid">
      <section className="panel"><div className="section-head"><div><div className="eyebrow">DISTRICT SNAPSHOT</div><h2>Demand vs current allocation</h2></div><span className="unit-label">MCM · demonstration period</span></div><div className="chart-box district-chart"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.water_by_district} margin={{ left: -18, right: 10, top: 12, bottom: 2 }}><CartesianGrid stroke="#e8edf0" vertical={false} /><XAxis dataKey="district" tickLine={false} axisLine={false} fontSize={11} /><YAxis tickLine={false} axisLine={false} fontSize={11} /><Tooltip /><Bar dataKey="demand_mcm" name="Demand" fill="#267ab6" radius={[3, 3, 0, 0]} /><Bar dataKey="allocation_mcm" name="Allocation" fill="#7ba883" radius={[3, 3, 0, 0]} /></BarChart></ResponsiveContainer></div></section>
      <section className="panel source-panel"><div className="section-head"><div><div className="eyebrow">SYSTEM STATUS</div><h2>Data and decision controls</h2></div></div><StatusRow label="Source and canal network" status="Illustrative graph" color="blue" /><StatusRow label="GIS boundaries" status="Not configured" color="amber" /><StatusRow label="Groundwater recharge" status="Not modeled" color="slate" /><StatusRow label="Operational commands" status="Disabled" color="green" /><p className="fine-print">Measured and model-derived datasets must be validated before a pilot. This dashboard does not issue dam or canal instructions.</p></section>
    </div>}
  </>;
}

function Metric({ label, value, sub, tone }: { label: string; value: string; sub: string; tone: string }) {
  return <div className={`metric metric-${tone}`}><div className="metric-top"><span>{label}</span><i /></div><strong>{value}</strong><small>{sub}</small></div>;
}
function StatusRow({ label, status, color }: { label: string; status: string; color: string }) { return <div className="status-row"><span>{label}</span><b className={`status-chip ${color}`}>{status}</b></div>; }
