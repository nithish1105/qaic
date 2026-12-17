"use client";

import * as React from "react";
import * as d3 from "d3";
import type { GroundwaterStationSeriesResponse } from "@/lib/api/client";

interface Props {
  station: GroundwaterStationSeriesResponse;
}

export function GroundwaterAnalyticsCharts({ station }: Props) {
  const [axisMode, setAxisMode] = React.useState<"depth_m" | "head_masl">("depth_m");
  const svgRef = React.useRef<SVGSVGElement | null>(null);
  const seasonSvgRef = React.useRef<SVGSVGElement | null>(null);

  React.useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;
    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();

    const pts = (station.series || []).map((p) => ({
      date: new Date(p.date),
      value: axisMode === "depth_m" ? p.depth_to_water_m : p.water_level_masl,
      quality: p.quality,
    }));
    if (pts.length === 0) return;

    const width = 680;
    const height = 250;
    const margin = { top: 18, right: 20, bottom: 32, left: 52 };
    const innerW = width - margin.left - margin.right;
    const innerH = height - margin.top - margin.bottom;

    const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

    const xExtent = d3.extent(pts, (d) => d.date) as [Date, Date];
    const x = d3.scaleTime().domain(xExtent).range([0, innerW]);

    const yMin = (d3.min(pts, (d) => d.value) ?? 0) - 0.8;
    const yMax = (d3.max(pts, (d) => d.value) ?? 15) + 0.8;
    // Depth below ground increases downwards naturally (shallow/full at top, deeper bgl lower)
    const y =
      axisMode === "depth_m"
        ? d3.scaleLinear().domain([yMin, yMax]).range([0, innerH])
        : d3.scaleLinear().domain([yMin, yMax]).range([innerH, 0]);

    // Subtle gridlines
    g.append("g")
      .attr("opacity", 0.14)
      .call(
        d3
          .axisLeft(y)
          .ticks(5)
          .tickSize(-innerW)
          .tickFormat(() => "")
      )
      .selectAll("line")
      .attr("stroke", "#8FD6E8");

    g.append("g")
      .attr("transform", `translate(0,${innerH})`)
      .call(d3.axisBottom(x).ticks(5))
      .attr("color", "#9BB4C7")
      .selectAll("text")
      .attr("font-size", "10px");

    g.append("g")
      .call(d3.axisLeft(y).ticks(5))
      .attr("color", "#9BB4C7")
      .selectAll("text")
      .attr("font-size", "10px");

    // Area + line using validated ('good') readings
    const goodPts = pts.filter((p) => p.quality === "good");
    const linePts = goodPts.length >= 2 ? goodPts : pts.filter((p) => p.quality !== "bad");

    const line = d3
      .line<{ date: Date; value: number }>()
      .x((d) => x(d.date))
      .y((d) => y(d.value))
      .curve(d3.curveMonotoneX);

    g.append("path")
      .datum(linePts)
      .attr("fill", "none")
      .attr("stroke", axisMode === "depth_m" ? "#2DE2E6" : "#7BD389")
      .attr("stroke-width", 2.2)
      .attr("d", line);

    // Individual quality-coded points
    g.selectAll("circle.pt")
      .data(pts)
      .enter()
      .append("circle")
      .attr("class", "pt")
      .attr("cx", (d) => x(d.date))
      .attr("cy", (d) => y(d.value))
      .attr("r", (d) => (d.quality === "good" ? 3.2 : 4.6))
      .attr("fill", (d) =>
        d.quality === "good" ? "#7BD389" : d.quality === "suspect" ? "#FFB454" : "#FF6B6B"
      )
      .attr("stroke", "#04121F")
      .attr("stroke-width", 1);

    g.append("text")
      .attr("x", 0)
      .attr("y", -5)
      .attr("fill", "#9BB4C7")
      .attr("font-size", "10px")
      .text(axisMode === "depth_m" ? "Depth to Water (m bgl — deeper downward)" : "Water-Table Head Elevation (m AMSL)");
  }, [station, axisMode]);

  React.useEffect(() => {
    const svgEl = seasonSvgRef.current;
    if (!svgEl) return;
    const svg = d3.select(svgEl);
    svg.selectAll("*").remove();

    const bars = station.seasonal_pattern || [];
    if (bars.length === 0) return;

    const width = 340;
    const height = 165;
    const margin = { top: 14, right: 12, bottom: 26, left: 38 };
    const innerW = width - margin.left - margin.right;
    const innerH = height - margin.top - margin.bottom;

    const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);
    const x = d3
      .scaleBand()
      .domain(bars.map((b) => `M${b.month}`))
      .range([0, innerW])
      .padding(0.28);
    const maxY = Math.max(10, (d3.max(bars, (b) => b.mean_depth_m) ?? 10) * 1.15);
    const y = d3.scaleLinear().domain([0, maxY]).range([innerH, 0]);

    g.append("g")
      .attr("transform", `translate(0,${innerH})`)
      .call(d3.axisBottom(x))
      .attr("color", "#9BB4C7")
      .selectAll("text")
      .attr("font-size", "10px");

    g.append("g")
      .call(d3.axisLeft(y).ticks(4))
      .attr("color", "#9BB4C7")
      .selectAll("text")
      .attr("font-size", "10px");

    g.selectAll("rect.bar")
      .data(bars)
      .enter()
      .append("rect")
      .attr("class", "bar")
      .attr("x", (b) => x(`M${b.month}`) ?? 0)
      .attr("y", (b) => y(b.mean_depth_m))
      .attr("width", x.bandwidth())
      .attr("height", (b) => Math.max(1, innerH - y(b.mean_depth_m)))
      .attr("rx", 3)
      .attr("fill", "#2DE2E6")
      .attr("opacity", 0.8);
  }, [station.seasonal_pattern]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-display text-base text-[#ECF6FA]">
            {station.site_name} ({station.station_code})
          </h3>
          <p className="text-xs text-[#9BB4C7]">
            Ground Elev: {station.elevation_masl ?? "—"} m AMSL · Pre: {station.pre_monsoon_depth_m ?? "—"} m bgl · Post:{" "}
            {station.post_monsoon_depth_m ?? "—"} m bgl · Net Rise:{" "}
            <strong className={Number(station.pre_to_post_rise_m || 0) >= 0 ? "text-[#7BD389]" : "text-[#FFB454]"}>
              {station.pre_to_post_rise_m !== null ? `${station.pre_to_post_rise_m >= 0 ? "+" : ""}${station.pre_to_post_rise_m} m` : "—"}
            </strong>
          </p>
        </div>
        <div className="flex items-center gap-1 rounded-md border border-[#8FD6E8]/20 bg-[#04121F]/80 p-1 text-xs">
          <button
            type="button"
            onClick={() => setAxisMode("depth_m")}
            className={`rounded px-2.5 py-1 transition ${
              axisMode === "depth_m" ? "bg-[#2DE2E6]/20 text-[#2DE2E6]" : "text-[#9BB4C7] hover:text-[#ECF6FA]"
            }`}
          >
            Depth (m bgl)
          </button>
          <button
            type="button"
            onClick={() => setAxisMode("head_masl")}
            className={`rounded px-2.5 py-1 transition ${
              axisMode === "head_masl" ? "bg-[#7BD389]/20 text-[#7BD389]" : "text-[#9BB4C7] hover:text-[#ECF6FA]"
            }`}
          >
            Head (m AMSL)
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
        <svg
          ref={svgRef}
          viewBox="0 0 680 250"
          className="h-auto w-full"
          role="img"
          aria-label={`D3 Hydrogeological time-series chart for ${station.site_name}`}
        />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#8FD6E8]/10 pt-2 text-[11px] text-[#9BB4C7]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-[#7BD389]" /> Validated (`good`)
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-[#FFB454]" /> Flagged (`suspect`)
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-full bg-[#FF6B6B]" /> Rejected (`bad`)
            </span>
          </div>
          <span>
            Mann-Kendall p={station.trend.mk_p_value} · Sen slope={station.trend.sen_depth_slope_m_yr} m/yr (
            {station.trend.statistically_significant ? "statistically significant" : "not statistically significant"})
          </span>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3">
          <div className="mb-1 text-xs font-medium text-[#ECF6FA]">Monthly Mean Depth Pattern (m bgl)</div>
          <svg
            ref={seasonSvgRef}
            viewBox="0 0 340 165"
            className="h-auto w-full"
            role="img"
            aria-label="Seasonal monthly groundwater depth pattern"
          />
        </div>

        <div className="rounded-xl border border-[#8FD6E8]/15 bg-[#04121F]/70 p-3 text-xs">
          <div className="mb-2 font-medium text-[#ECF6FA]">Nearby Piezometer Comparison</div>
          {station.nearby_wells.length === 0 ? (
            <p className="text-[#9BB4C7]">No sibling piezometers within comparison zone.</p>
          ) : (
            <div className="space-y-1.5">
              {station.nearby_wells.map((w) => (
                <div key={w.station_code} className="flex items-center justify-between rounded border border-[#8FD6E8]/10 bg-[#071A2C]/60 px-2.5 py-1.5">
                  <span className="truncate text-[#ECF6FA]">{w.site_name}</span>
                  <span className="shrink-0 font-mono-tech text-[11px] text-[#9BB4C7]">
                    {w.distance_km} km · {w.latest_depth_m !== null ? `${w.latest_depth_m} m` : "—"} ·{" "}
                    <span className={w.device_status === "active" ? "text-[#7BD389]" : "text-[#FFB454]"}>
                      {w.device_status}
                    </span>
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
