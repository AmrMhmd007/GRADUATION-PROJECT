import { useMemo, useRef, useState } from "react";
import schematicRaw from "../../data/aiu-master-plan-schematic.json?raw";
import inventoryRaw from "../../data/aiu-master-plan-inventory.json?raw";
import { Card, Chip, Icon, State } from "./ui";

// Conceptual sketch of the October 2020 master plan. Units are page units, NOT
// geographic coordinates: no scale, no north, no footprints, nothing built is
// implied. This data never reaches the map or the GeoJSON.
const schematic = JSON.parse(schematicRaw);
const inventory = JSON.parse(inventoryRaw);
const GROUP = Object.fromEntries(schematic.groups.map((g) => [g.id, g]));
const BLOCK_OF = Object.fromEntries(schematic.blocks.flatMap((b) => b.labels.map((l) => [l, b])));
const LABELS = inventory.facilities.map((f, i) => ({ ...f, n: i + 1, block: BLOCK_OF[f.id] }));
const FULL = { x: 0, y: 0, w: 100, h: 100 };

// Marker positions inside a block (units): a row, or 2x2 for four labels.
function markerSpots(b) {
  const n = b.labels.length, gap = 4;
  return b.labels.map((id, i) => {
    if (n === 4) return { id, x: b.x + (i % 2 ? gap / 2 : -gap / 2), y: b.y + (i < 2 ? -gap / 2 : gap / 2) };
    return { id, x: b.x + (i - (n - 1) / 2) * gap, y: b.y };
  });
}

export default function HistoricalMasterPlan() {
  const [selId, setSelId] = useState(null);
  const [query, setQuery] = useState("");
  const [view, setView] = useState(FULL);
  const [drag, setDrag] = useState(null);
  const svgRef = useRef(null);
  const sel = LABELS.find((l) => l.id === selId) || null;
  const selBlock = sel?.block || null;
  const q = query.trim().toLowerCase();
  const shown = LABELS.filter((l) => l.original_name.toLowerCase().includes(q));
  const outline = schematic.site_outline_page_units.map((p) => p.join(",")).join(" ");
  const spots = useMemo(() => schematic.blocks.flatMap((b) => markerSpots(b).map((s) => ({ ...s, block: b }))), []);

  const zoom = (f) => setView((v) => {
    const w = Math.min(100, Math.max(25, v.w * f)), h = w;
    return { x: Math.min(100 - w, Math.max(0, v.x + (v.w - w) / 2)), y: Math.min(100 - h, Math.max(0, v.y + (v.h - h) / 2)), w, h };
  });
  const down = (e) => { e.currentTarget.setPointerCapture?.(e.pointerId); setDrag({ cx: e.clientX, cy: e.clientY, v: view }); };
  const move = (e) => {
    if (!drag) return;
    const r = svgRef.current.getBoundingClientRect();
    const k = drag.v.w / r.width;
    const nx = drag.v.x - (e.clientX - drag.cx) * k, ny = drag.v.y - (e.clientY - drag.cy) * k;
    setView({ ...drag.v, x: Math.min(100 - drag.v.w, Math.max(0, nx)), y: Math.min(100 - drag.v.h, Math.max(0, ny)) });
  };
  const pick = (id) => setSelId((cur) => (cur === id ? null : id));

  return (
    <div className="ci-root ci-stack">
      <div className="ci-hmp-banner" role="note">
        <Icon name="info" size={18} />
        <strong>{schematic.banner}</strong>
        <span>Conceptual sketch of the printed master plan (page 6, Faculties &amp; Scientific Departments Vol. 2, October 2020). No scale, no north, no surveyed footprints. Nothing shown here is confirmed built.</span>
      </div>
      <div className="ci-hmp">
        <div className="ci-hmp-canvas">
          <div className="ci-hmp-tools">
            <button type="button" className="ci-icon-btn" onClick={() => zoom(0.8)} aria-label="Zoom in"><Icon name="plus" /></button>
            <button type="button" className="ci-icon-btn" onClick={() => zoom(1.25)} aria-label="Zoom out"><Icon name="minus" /></button>
            <button type="button" className="ci-icon-btn" onClick={() => setView(FULL)} aria-label="Fit to view" title="Fit to view"><Icon name="fit" /></button>
          </div>
          <svg ref={svgRef} className="ci-hmp-svg" data-drag={!!drag} viewBox={`${view.x} ${view.y} ${view.w} ${view.h}`} role="img"
            aria-label="Conceptual sketch of the historical master plan, not geographically verified"
            onPointerDown={down} onPointerMove={move} onPointerUp={() => setDrag(null)} onPointerLeave={() => setDrag(null)}>
            <rect x="-50" y="-50" width="200" height="200" fill="#f6f7fb" />
            <polygon points={outline} fill="#fff" stroke="#9aa0b8" strokeWidth=".4" strokeDasharray="1.6 1" />
            {schematic.blocks.map((b) => {
              const g = GROUP[b.group];
              const active = selBlock?.id === b.id;
              const uncertain = b.placement_confidence === "LOW";
              return (
                <rect key={b.id} x={b.x - b.w / 2} y={b.y - b.h / 2} width={b.w} height={b.h} rx="1"
                  fill={g.color} fillOpacity={b.labels.length ? 0.78 : 0.45}
                  stroke={active ? "#a81a1f" : uncertain ? "#1c1a4e" : "#fff"} strokeWidth={active ? 1 : uncertain ? 0.5 : 0.3}
                  strokeDasharray={uncertain ? "1.4 .9" : undefined} onClick={() => b.labels.length && pick(b.labels[0])} style={{ cursor: b.labels.length ? "pointer" : "default" }}>
                  <title>{b.labels.length ? b.labels.map((l) => LABELS.find((x) => x.id === l).original_name).join(" / ") : "Block with no label on the plan"}</title>
                </rect>
              );
            })}
            {spots.map((s) => {
              const l = LABELS.find((x) => x.id === s.id);
              const on = selId === s.id;
              return (
                <g key={s.id} onClick={() => pick(s.id)} style={{ cursor: "pointer" }}>
                  <circle cx={s.x} cy={s.y} r="1.9" fill={on ? "#a81a1f" : "#1c1a4e"} stroke="#fff" strokeWidth=".4" />
                  <text className="ci-mk" x={s.x} y={s.y + 0.95} fontSize="2.6" fontWeight="700" fill="#fff" textAnchor="middle">{l.n}</text>
                </g>
              );
            })}
          </svg>
          <div className="ci-hmp-foot">
            <span>Source: printed p.6 (PDF p.8) · October 2020 · official AIU publication</span>
            <span>Drag to pan · numbers are reference numbers added here, not printed on the plan</span>
          </div>
        </div>

        <div className="ci-hmp-side">
          <Card title="Legend">
            <div className="ci-legend-row">
              {schematic.groups.map((g) => <span key={g.id}><i className="ci-sw" style={{ background: g.color }} />{g.label}</span>)}
              <span><i className="ci-sw u" style={{ borderStyle: "dashed", borderColor: "#1c1a4e", background: "#fff" }} />Uncertain label-to-block reading</span>
            </div>
            <p className="ci-meta" style={{ margin: "8px 0 0" }}>{schematic.grouping_note}</p>
          </Card>
          <Card title={`Labels as printed (${LABELS.length})`} icon="building">
            <div className="ci-search" style={{ margin: "0 0 8px", position: "relative" }}>
              <Icon name="search" size={15} />
              <input type="search" placeholder="Search labels…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search master plan labels" />
            </div>
            <ul className="ci-labels">
              {shown.map((l) => (
                <li key={l.id}>
                  <button type="button" className="ci-label-btn" aria-pressed={selId === l.id || (selBlock && l.block?.id === selBlock.id)} onClick={() => pick(l.id)}>
                    <span className="ci-label-inner">
                      <span className="ci-num" style={{ background: GROUP[l.block.group].color }}>{l.n}</span>
                      <span className="ci-label-text">
                        {l.original_name}
                        {l.block.placement_confidence === "LOW" && <span className="ci-label-flag">Block association uncertain</span>}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {shown.length === 0 && <State kind="empty" compact title={`No label matches “${query}”`} />}
          </Card>
          {sel && (
            <Card title={`Label ${sel.n}`}>
              <p style={{ margin: "0 0 6px", fontWeight: 600 }}>{sel.original_name}</p>
              <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 6 }}>
                <Chip tone="warn">Planned, not confirmed built</Chip>
                {sel.block.placement_confidence === "LOW" ? <Chip tone="bad">Uncertain block</Chip> : <Chip>Block reading: medium</Chip>}
              </div>
              <p className="ci-meta" style={{ margin: 0 }}>{sel.leader_note}. Printed on page {sel.document_page}.</p>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
