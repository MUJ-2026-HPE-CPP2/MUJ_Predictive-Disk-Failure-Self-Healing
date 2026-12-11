import { useEffect, useMemo, useRef, useState } from "react";
import type { Day, DriveDetail, Meta, Topology } from "../types";
import { api } from "../api";

type Props = {
  meta: Meta;
  topo: Topology;
  states: Uint8Array | null;
  day: Day | null;
  baseline: boolean;
  selected: number | null;
  onSelect: (idx: number) => void;
  maxHeight: number;
  focusMaxHeight?: number;
};

type Layout = {
  cell: number;
  gap: number;
  width: number;
  height: number;
  tileW: number;
  tileH: number;
  tileGap: number;
  gutter: number;
  x: Int32Array;
  y: Int32Array;
  visible: Uint8Array;
  blocks: { dc: number; top: number; height: number; perRow: number; vaults: number[] }[];
  slotIndex: Map<number, number>;
};

const SURFACE = "#0b0f17";
const TILE_BG = "#121826";
const WATCH = "#d28e05";

function hexRgb(h: string): [number, number, number] {
  const s = h.replace("#", "");
  return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
}
const rgbStr = (c: [number, number, number]) => `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;

function computeLayout(topo: Topology, focus: number | null, width: number, maxH: number): Layout {
  const P = Math.max(1, topo.pods_per_vault);
  const S = Math.max(1, topo.slots_per_pod);
  const gutter = width < 700 ? 84 : 120;
  const dcs = topo.datacenters.map((_, i) => i).filter((i) => focus === null || i === focus);
  const vaultsOf = new Map<number, number[]>();
  topo.vaults.forEach((v, gi) => {
    const dcName = v.split("/")[0];
    const di = topo.datacenters.findIndex((d) => d.name === dcName);
    if (!vaultsOf.has(di)) vaultsOf.set(di, []);
    vaultsOf.get(di)!.push(gi);
  });
  let pick = { cell: 1, gap: 0, tileGap: 3, height: 0, blocks: [] as Layout["blocks"] };
  for (let cell = 30; cell >= 1; cell--) {
    const tileGap = Math.max(3, Math.round(cell * 0.9));
    const gap = cell >= 6 ? 2 : cell >= 3 ? 1 : 0;
    const tileW = S * cell;
    const tileH = P * cell;
    const perRow = Math.max(1, Math.floor((width - gutter + tileGap) / (tileW + tileGap)));
    let top = 8;
    const blocks: Layout["blocks"] = [];
    for (const dc of dcs) {
      const vaults = vaultsOf.get(dc) ?? [];
      const rows = Math.max(1, Math.ceil(vaults.length / perRow));
      const h = Math.max(rows * (tileH + tileGap) - tileGap, 34);
      blocks.push({ dc, top, height: h, perRow, vaults });
      top += h + 18;
    }
    pick = { cell, gap, tileGap, height: top, blocks };
    if (top <= maxH) break;
  }
  const { cell, gap, tileGap, blocks } = pick;
  const tileW = S * cell;
  const tileH = P * cell;
  const vaultPos = new Map<number, [number, number]>();
  for (const b of blocks) {
    b.vaults.forEach((gv, k) => {
      const r = Math.floor(k / b.perRow);
      const cidx = k % b.perRow;
      vaultPos.set(gv, [gutter + cidx * (tileW + tileGap), b.top + r * (tileH + tileGap)]);
    });
  }
  const x = new Int32Array(topo.n);
  const y = new Int32Array(topo.n);
  const visible = new Uint8Array(topo.n);
  const slotIndex = new Map<number, number>();
  for (let i = 0; i < topo.n; i++) {
    const vp = vaultPos.get(topo.vault[i]);
    if (!vp) continue;
    visible[i] = 1;
    x[i] = vp[0] + topo.slot[i] * cell;
    y[i] = vp[1] + topo.pod[i] * cell;
    slotIndex.set((topo.vault[i] * P + topo.pod[i]) * S + topo.slot[i], i); // later drive wins, as on the Streamlit map
  }
  return { cell, gap, width, height: pick.height, tileW, tileH, tileGap, gutter, x, y, visible, blocks, slotIndex };
}

export default function FleetMap({ meta, topo, states, day, baseline, selected, onSelect, maxHeight, focusMaxHeight }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const base = useRef<HTMLCanvasElement>(null);
  const overlay = useRef<HTMLCanvasElement>(null);
  const [width, setWidth] = useState(900);
  const [focus, setFocus] = useState<number | null>(null);
  const [hover, setHover] = useState<{ idx: number; x: number; y: number } | null>(null);
  const [hoverDetail, setHoverDetail] = useState<DriveDetail | null>(null);
  const prevColors = useRef<Map<number, [number, number, number]>>(new Map());
  const detailCache = useRef<Map<string, DriveDetail>>(new Map());

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setWidth(Math.max(320, Math.floor(el.clientWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const layout = useMemo(() => computeLayout(topo, focus, width, focus === null ? maxHeight : focusMaxHeight ?? maxHeight), [topo, focus, width, maxHeight, focusMaxHeight]);

  const codeName = useMemo(() => {
    const m: Record<number, string> = {};
    Object.entries(meta.state_codes).forEach(([k, v]) => (m[v] = k));
    return m;
  }, [meta]);
  const stateRgb = useMemo(() => {
    const m: Record<number, [number, number, number]> = {};
    Object.entries(meta.state_codes).forEach(([k, v]) => (m[v] = hexRgb(meta.state_colors[k] ?? "#2a3441")));
    return m;
  }, [meta]);

  const riskMap = useMemo(() => {
    const m = new Map<number, [number, number | null]>();
    day?.risk.forEach(([i, b, p]) => m.set(i, [b, p]));
    return m;
  }, [day]);

  const failedSet = useMemo(() => new Set(day?.failed_so_far ?? []), [day]);

  // The colour of every drive today: the engine's state colour; a drive the agent has not
  // touched but scored at or above the watch line glows toward amber by risk level
  // (components.render_fleet's rule). The baseline view shows only the real failures.
  const colorOf = (i: number): [number, number, number] => {
    if (baseline) {
      return failedSet.has(i) ? stateRgb[meta.state_codes.surprise] : stateRgb[0];
    }
    const code = states ? states[i] : 0;
    const c = stateRgb[code] ?? stateRgb[0];
    const r = riskMap.get(i);
    if (r && code === 0) {
      const a = 0.25 + 0.15 * r[0];
      const w = hexRgb(WATCH);
      return [c[0] * (1 - a) + w[0] * a, c[1] * (1 - a) + w[1] * a, c[2] * (1 - a) + w[2] * a];
    }
    return c;
  };

  // Base layer: tiles, labels, then drives; drives whose colour changed fade in over 450 ms.
  useEffect(() => {
    const cv = base.current;
    if (!cv) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = layout.width * dpr;
    cv.height = layout.height * dpr;
    cv.style.width = `${layout.width}px`;
    cv.style.height = `${layout.height}px`;
    const ctx = cv.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const { cell, gap } = layout;
    const sz = Math.max(1, cell - gap);
    const next = new Map<number, [number, number, number]>();
    const changed: number[] = [];
    for (let i = 0; i < topo.n; i++) {
      if (!layout.visible[i]) continue;
      const c = colorOf(i);
      next.set(i, c);
      const p = prevColors.current.get(i);
      if (p && (Math.abs(p[0] - c[0]) + Math.abs(p[1] - c[1]) + Math.abs(p[2] - c[2]) > 6)) changed.push(i);
    }
    const drawStatic = () => {
      ctx.fillStyle = SURFACE;
      ctx.fillRect(0, 0, layout.width, layout.height);
      ctx.textBaseline = "top";
      for (const b of layout.blocks) {
        const dc = topo.datacenters[b.dc];
        ctx.fillStyle = "#e6edf3";
        ctx.font = "600 13px Inter, system-ui, sans-serif";
        ctx.fillText(dc.name === "unplaced" ? "unplaced" : dc.name.toUpperCase(), 8, b.top);
        ctx.fillStyle = "#8b96a5";
        ctx.font = "11px Inter, system-ui, sans-serif";
        const cnt = dc.drives >= 1000 ? `${(dc.drives / 1000).toFixed(0)}k drives` : `${dc.drives} drive${dc.drives === 1 ? "" : "s"}`;
        ctx.fillText(cnt, 8, b.top + 17);
        ctx.fillText(`${b.vaults.length} vault${b.vaults.length === 1 ? "" : "s"}`, 8, b.top + 31);
        b.vaults.forEach((_, k) => {
          const r = Math.floor(k / b.perRow);
          const cc = k % b.perRow;
          const tx = layout.gutter + cc * (layout.tileW + layout.tileGap);
          const ty = b.top + r * (layout.tileH + layout.tileGap);
          ctx.fillStyle = TILE_BG;
          ctx.fillRect(tx - 1, ty - 1, layout.tileW + 2 - gap, layout.tileH + 2 - gap);
          if (cell >= 10) {
            ctx.fillStyle = "#161d2b";
            for (let pod = 0; pod < topo.pods_per_vault; pod++)
              for (let s = 0; s < topo.slots_per_pod; s++) ctx.fillRect(tx + s * cell, ty + pod * cell, sz, sz);
          }
        });
      }
    };
    const drawCells = (mix: number) => {
      // group by colour: far fewer fillStyle switches on a 300k-drive fleet
      const groups = new Map<string, number[]>();
      for (const [i, c] of next) {
        let col = c;
        if (mix < 1 && changed.length) {
          const p = prevColors.current.get(i);
          if (p && changedSet.has(i)) col = [p[0] + (c[0] - p[0]) * mix, p[1] + (c[1] - p[1]) * mix, p[2] + (c[2] - p[2]) * mix];
        }
        const k = rgbStr(col);
        let g = groups.get(k);
        if (!g) groups.set(k, (g = []));
        g.push(i);
      }
      for (const [k, ids] of groups) {
        ctx.fillStyle = k;
        for (const i of ids) ctx.fillRect(layout.x[i], layout.y[i], sz, sz);
      }
    };
    const changedSet = new Set(changed);
    let raf = 0;
    const t0 = performance.now();
    const frame = (t: number) => {
      const mix = Math.min(1, (t - t0) / 450);
      drawStatic();
      drawCells(mix);
      if (mix < 1) raf = requestAnimationFrame(frame);
      else prevColors.current = next;
    };
    if (changed.length && changed.length < 50000) raf = requestAnimationFrame(frame);
    else {
      drawStatic();
      drawCells(1);
      prevColors.current = next;
    }
    return () => {
      cancelAnimationFrame(raf);
      prevColors.current = next;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [layout, states, riskMap, baseline, failedSet, topo, meta]);

  // Overlay: pulsing rings on today's events, and the selected drive.
  useEffect(() => {
    const cv = overlay.current;
    if (!cv) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = layout.width * dpr;
    cv.height = layout.height * dpr;
    cv.style.width = `${layout.width}px`;
    cv.style.height = `${layout.height}px`;
    const ctx = cv.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const rings = baseline
      ? (day?.rings ?? []).filter((r) => failedSet.has(r.drive_idx)).map((r) => ({ ...r, color: "#dc3c3d" }))
      : day?.rings ?? [];
    const half = Math.max(1, layout.cell - layout.gap) / 2;
    let raf = 0;
    const t0 = performance.now();
    const draw = (t: number) => {
      ctx.clearRect(0, 0, layout.width, layout.height);
      const phase = ((t - t0) % 1600) / 1600;
      for (const r of rings) {
        const i = r.drive_idx;
        if (i < 0 || !layout.visible[i]) continue;
        const cx = layout.x[i] + half;
        const cy = layout.y[i] + half;
        const rad = half + 3 + phase * (8 + layout.cell * 0.6);
        ctx.globalAlpha = 1 - phase;
        ctx.strokeStyle = r.color;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(cx, cy, rad, 0, Math.PI * 2);
        ctx.stroke();
        ctx.globalAlpha = 1;
        ctx.strokeStyle = r.color;
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.arc(cx, cy, half + 2, 0, Math.PI * 2);
        ctx.stroke();
      }
      if (selected !== null && layout.visible[selected]) {
        const cx = layout.x[selected] + half;
        const cy = layout.y[selected] + half;
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(cx, cy, half + 5, 0, Math.PI * 2);
        ctx.stroke();
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [layout, day, selected, baseline, failedSet]);

  const hit = (mx: number, my: number): number | null => {
    const P = topo.pods_per_vault;
    const S = topo.slots_per_pod;
    for (const b of layout.blocks) {
      if (my < b.top - 2 || my > b.top + b.height + 2) continue;
      const cc = Math.floor((mx - layout.gutter) / (layout.tileW + layout.tileGap));
      const r = Math.floor((my - b.top) / (layout.tileH + layout.tileGap));
      if (cc < 0 || cc >= b.perRow || r < 0) return null;
      const gv = b.vaults[r * b.perRow + cc];
      if (gv === undefined) return null;
      const tx = layout.gutter + cc * (layout.tileW + layout.tileGap);
      const ty = b.top + r * (layout.tileH + layout.tileGap);
      // a little slack on tiny cells so a single pixel is still easy to hover
      const slack = layout.cell < 4 ? 1 : 0;
      for (let dy = -slack; dy <= slack; dy++)
        for (let dx = -slack; dx <= slack; dx++) {
          const s = Math.floor((mx - tx) / layout.cell) + dx;
          const p = Math.floor((my - ty) / layout.cell) + dy;
          if (s < 0 || s >= S || p < 0 || p >= P) continue;
          const idx = layout.slotIndex.get((gv * P + p) * S + s);
          if (idx !== undefined) return idx;
        }
      return null;
    }
    return null;
  };

  const blockAt = (mx: number, my: number): number | null => {
    if (mx > layout.gutter - 4) return null;
    const b = layout.blocks.find((bb) => my >= bb.top - 2 && my <= bb.top + Math.max(bb.height, 44));
    return b ? b.dc : null;
  };

  useEffect(() => {
    if (!hover || !day) {
      setHoverDetail(null);
      return;
    }
    const id = topo.drive_id[hover.idx];
    const key = `${id}@${day.index}`;
    const cached = detailCache.current.get(key);
    if (cached) {
      setHoverDetail(cached);
      return;
    }
    setHoverDetail(null);
    const t = setTimeout(() => {
      api.drive(id, day.index).then((d) => {
        detailCache.current.set(key, d);
        setHoverDetail(d);
      }).catch(() => undefined);
    }, 160);
    return () => clearTimeout(t);
  }, [hover?.idx, day?.index]); // eslint-disable-line react-hooks/exhaustive-deps

  const hv = hover ? hover.idx : null;
  const risk = hv !== null ? riskMap.get(hv) : undefined;
  const stateName = hv !== null ? (baseline ? (failedSet.has(hv) ? "surprise" : "healthy") : codeName[states ? states[hv] : 0]) : "";
  const todays = hv !== null && day ? day.feed.filter((f) => f.drive_idx === hv) : [];
  const smartLine = hoverDetail?.smart
    ? Object.entries(hoverDetail.smart)
        .filter(([k, v]) => k !== "p_fail" && v !== null && v !== undefined)
        .slice(0, 6)
    : [];

  return (
    <div className="fleet" ref={wrap}>
      <div className="crumbs">
        <button className={focus === null ? "on" : ""} onClick={() => setFocus(null)}>All datacenters</button>
        {topo.datacenters.map((d, i) => (
          <button key={d.name} className={focus === i ? "on" : ""} onClick={() => setFocus(focus === i ? null : i)}>
            {d.name}
          </button>
        ))}
        <span className="crumb-note">
          datacenter → vault (20 storage pods) → pod (60 drive slots) · Backblaze's own layout
        </span>
      </div>
      <div className="fleet-canvas" style={{ height: layout.height }}>
        <canvas ref={base} />
        <canvas
          ref={overlay}
          className="overlay"
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const mx = e.clientX - rect.left;
            const my = e.clientY - rect.top;
            const i = hit(mx, my);
            e.currentTarget.style.cursor = i !== null || blockAt(mx, my) !== null ? "pointer" : "default";
            setHover(i === null ? null : { idx: i, x: mx, y: my });
          }}
          onMouseLeave={() => setHover(null)}
          onClick={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const mx = e.clientX - rect.left;
            const my = e.clientY - rect.top;
            const i = hit(mx, my);
            if (i !== null) onSelect(i);
            else {
              const b = blockAt(mx, my);
              if (b !== null) setFocus(focus === b ? null : b);
            }
          }}
        />
        {hover && hv !== null && (
          <div
            className="tip"
            style={{
              left: Math.min(hover.x + 16, layout.width - 290),
              top: hover.y + 16 > layout.height - 200 ? Math.max(0, hover.y - 210) : hover.y + 16,
            }}
          >
            <div className="tip-h">
              <span className="dot" style={{ background: meta.state_colors[stateName] }} />
              <b>{topo.drive_id[hv]}</b>
            </div>
            <div className="tip-r"><span>Model</span>{topo.models[topo.model[hv]]}{topo.capacity_tb[hv] ? ` · ${topo.capacity_tb[hv]} TB` : ""}</div>
            <div className="tip-r"><span>Where</span>{topo.vaults[topo.vault[hv]].replace("/", " · vault ")} · pod {topo.pod[hv]} · slot {topo.slot[hv]}</div>
            <div className="tip-r">
              <span>Risk</span>
              {risk ? `${risk[1]?.toFixed(3) ?? "—"} · ${meta.risk_levels[String(risk[0])]}` : hoverDetail?.score != null ? `${hoverDetail.score.toFixed(3)} · below the watch line` : `below the watch line (< ${meta.thresholds.warn.toFixed(3)})`}
            </div>
            <div className="tip-r"><span>State</span>{meta.state_labels[stateName] ?? stateName}</div>
            {todays.length > 0 && !baseline && (
              <div className="tip-r"><span>Today</span>{todays.map((t) => t.headline).join(", ")}</div>
            )}
            {smartLine.length > 0 && (
              <div className="tip-smart">
                {smartLine.map(([k, v]) => (
                  <span key={k}>{k.replace(/_/g, " ")} <b>{Number(v).toLocaleString()}</b></span>
                ))}
              </div>
            )}
            {hoverDetail && !hoverDetail.smart && <div className="tip-foot">SMART counters: not in this recording for this drive today</div>}
            <div className="tip-foot">Click to trace this drive through the pipeline</div>
          </div>
        )}
      </div>
    </div>
  );
}
