import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import BuildingSummary from "./BuildingSummary";
import { SOURCES, buildBuildingIndex, drawableFootprints, referencePoint, sourceTitle } from "./campusGeo";
import { Chip, Icon, KV, MappingChip, State } from "./ui";

// Licensed basemaps are configured by the deployer; none is bundled.
const SAT_URL = import.meta.env.VITE_SATELLITE_TILE_URL || "";
const SAT_ATTR = import.meta.env.VITE_SATELLITE_ATTRIBUTION || "";
const CLEAN_URL = import.meta.env.VITE_CLEAN_TILE_URL || "";
const CLEAN_ATTR = import.meta.env.VITE_CLEAN_ATTRIBUTION || "";
const HOME_ZOOM = 16;

const EMPTY = [];

export default function CampusTwinMap({ campus, onOpenProfile }) {
  const el = useRef(null);
  const mapRef = useRef(null);
  const layers = useRef({});
  const [leftOpen, setLeftOpen] = useState(true);
  const [layersOpen, setLayersOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [selectedKey, setSelectedKey] = useState(null);
  const [base, setBase] = useState(CLEAN_URL ? "clean" : "none");
  const [showFootprints, setShowFootprints] = useState(true);
  const [showRef, setShowRef] = useState(true);

  const footprints = useMemo(() => drawableFootprints(), []);
  const ref = useMemo(() => referencePoint(), []);
  const backend = campus.buildings?.ok ? campus.buildings.v : EMPTY;
  const rows = useMemo(() => buildBuildingIndex(backend), [backend]);
  const selected = rows.find((r) => r.key === selectedKey) || null;
  const q = query.trim().toLowerCase();
  const matches = rows.filter((r) => r.name.toLowerCase().includes(q));
  const groups = [
    { id: "mapped", title: "Mapped", items: matches.filter((r) => r.mapped) },
    { id: "approx", title: "Approximate location", items: matches.filter((r) => !r.mapped && r.status === "APPROXIMATE") },
    { id: "unmapped", title: "Unmapped", items: matches.filter((r) => !r.mapped && r.status !== "APPROXIMATE") },
  ].filter((g) => g.items.length);
  const unmapped = rows.filter((r) => !r.mapped).length;

  // Map is created once.
  useEffect(() => {
    const map = L.map(el.current, {
      center: ref ? [ref.lat, ref.lng] : [30.8116875, 28.9298125], zoom: HOME_ZOOM, minZoom: 3, maxZoom: 20,
      zoomControl: false, preferCanvas: true,
    });
    map.attributionControl.setPrefix("Leaflet");
    mapRef.current = map;
    return () => { map.remove(); mapRef.current = null; layers.current = {}; };
  }, [ref]);

  // The container resizes when the side panels open or close.
  useEffect(() => {
    const t = setTimeout(() => mapRef.current?.invalidateSize(), 250);
    return () => clearTimeout(t);
  }, [leftOpen, selectedKey]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    layers.current.base?.remove();
    layers.current.base = null;
    const cfg = base === "satellite" ? [SAT_URL, SAT_ATTR] : base === "clean" ? [CLEAN_URL, CLEAN_ATTR] : null;
    if (cfg && cfg[0]) layers.current.base = L.tileLayer(cfg[0], { attribution: cfg[1], maxZoom: 20 }).addTo(map);
  }, [base]);

  // Verified polygons only; if none exist nothing is drawn.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    layers.current.fp?.remove();
    layers.current.fp = null;
    if (!showFootprints || footprints.length === 0) return;
    layers.current.fp = L.geoJSON(footprints, {
      style: (f) => {
        const sel = selected?.feature?.id === f.id;
        return { color: sel ? "#a81a1f" : "#27408f", weight: sel ? 3 : 1.5, fillColor: sel ? "#a81a1f" : "#4c6fd0", fillOpacity: sel ? 0.35 : 0.25 };
      },
      onEachFeature: (f, layer) => {
        layer.bindTooltip(f.properties.name, { sticky: true, className: "ci-tip" });
        layer.on("click", () => setSelectedKey(rows.find((r) => r.feature?.id === f.id)?.key ?? f.id));
      },
    }).addTo(map);
  }, [footprints, showFootprints, selected, rows]);

  // Approximate reference point. The ring is a fixed pixel size: it signals
  // "accuracy unknown" and is NOT a distance on the ground.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ref) return;
    layers.current.ref?.remove();
    layers.current.ref = null;
    if (!showRef) return;
    const ring = L.circleMarker([ref.lat, ref.lng], { radius: 22, color: "#b7791f", weight: 1.5, dashArray: "4 4", fillColor: "#f2c14e", fillOpacity: 0.1, interactive: false });
    const dot = L.circleMarker([ref.lat, ref.lng], { radius: 6, color: "#fff", weight: 2, fillColor: "#b7791f", fillOpacity: 1 })
      .bindTooltip("Approximate campus reference · accuracy unknown", { className: "ci-tip", direction: "top", offset: [0, -6] });
    layers.current.ref = L.layerGroup([ring, dot]).addTo(map);
  }, [ref, showRef]);

  const choose = (row) => {
    setSelectedKey(row.key);
    if (row.mapped && mapRef.current) mapRef.current.flyToBounds(L.geoJSON(row.feature).getBounds(), { maxZoom: 19, duration: 0.5 });
  };
  const home = () => ref && mapRef.current?.flyTo([ref.lat, ref.lng], HOME_ZOOM, { duration: 0.5 });
  const dataset = SOURCES.length;

  return (
    <div className="ci-root">
      <div className="ci-twin" data-left={leftOpen} data-right={!!selected}>
        <aside className="ci-side" aria-label="Buildings">
          <div className="ci-side-head">
            <h3>Buildings</h3>
            <button type="button" className="ci-icon-btn" onClick={() => setLeftOpen(false)} aria-label="Collapse building list" title="Collapse"><Icon name="panel" /></button>
          </div>
          <div className="ci-search">
            <Icon name="search" size={15} />
            <input type="search" placeholder="Search buildings…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search buildings by name" />
          </div>
          <div className="ci-side-body">
            <p className="ci-meta" style={{ margin: "0 6px 4px" }}>{rows.length} building{rows.length === 1 ? "" : "s"} · {unmapped} unmapped. No verified category data exists, so records are grouped by mapping status.</p>
            {campus.buildings && !campus.buildings.ok && <State kind="unavailable" compact title="Backend buildings unavailable">{campus.buildings.error}</State>}
            {groups.map((g) => (
              <div key={g.id}>
                <div className="ci-group-title"><span>{g.title}</span><span>{g.items.length}</span></div>
                {g.items.map((r) => {
                  const p = r.feature?.properties;
                  return (
                    <button key={r.key} type="button" className="ci-row" aria-pressed={r.key === selectedKey} onClick={() => choose(r)}>
                      <span className="ci-row-top"><span className="ci-row-name">{r.name}</span><MappingChip status={r.status} mapped={r.mapped} /></span>
                      <span className="ci-row-sub">
                        {p ? `${(p.source_ids || []).map(sourceTitle).join(", ") || "no source"} · confidence ${p.confidence}` : "Backend record only · no map data"}
                      </span>
                    </button>
                  );
                })}
              </div>
            ))}
            {groups.length === 0 && <State kind="empty" compact title={q ? `No building matches “${query}”` : "No buildings"}>{q ? "Try a different name." : "Add buildings in Smart Building or the door form."}</State>}
          </div>
        </aside>

        <div className="ci-stage">
          <div ref={el} className="ci-map" role="application" aria-label="Campus map" />
          {!leftOpen && (
            <div className="ci-float ci-reopen">
              <button type="button" className="ci-icon-btn" onClick={() => setLeftOpen(true)} aria-label="Open building list" title="Buildings"><Icon name="building" /></button>
            </div>
          )}
          <div className="ci-float ci-tools">
            <div className="ci-tools-group">
              <button type="button" className="ci-icon-btn" onClick={() => mapRef.current?.zoomIn()} aria-label="Zoom in"><Icon name="plus" /></button>
              <button type="button" className="ci-icon-btn" onClick={() => mapRef.current?.zoomOut()} aria-label="Zoom out"><Icon name="minus" /></button>
              <button type="button" className="ci-icon-btn" onClick={home} aria-label="Fit to campus reference point" title="Back to reference point"><Icon name="fit" /></button>
            </div>
            <div className="ci-tools-group">
              <button type="button" className="ci-icon-btn" onClick={() => setLayersOpen((o) => !o)} aria-expanded={layersOpen} aria-label="Layers and legend" title="Layers"><Icon name="layers" /></button>
            </div>
            {layersOpen && (
              <div className="ci-pop" role="group" aria-label="Layers">
                <h4>Basemap</h4>
                <label><input type="radio" name="base" checked={base === "none"} onChange={() => setBase("none")} /> Plain grid</label>
                <label data-disabled={!CLEAN_URL}><input type="radio" name="base" disabled={!CLEAN_URL} checked={base === "clean"} onChange={() => setBase("clean")} /> Clean map</label>
                {!CLEAN_URL && <span className="ci-meta">No licensed provider configured</span>}
                <label data-disabled={!SAT_URL}><input type="radio" name="base" disabled={!SAT_URL} checked={base === "satellite"} onChange={() => setBase("satellite")} /> Satellite</label>
                {!SAT_URL && <span className="ci-meta">No licensed provider configured</span>}
                <h4>Overlays</h4>
                <label><input type="checkbox" checked={showFootprints} onChange={(e) => setShowFootprints(e.target.checked)} /> Verified footprints ({footprints.length})</label>
                <label><input type="checkbox" checked={showRef} onChange={(e) => setShowRef(e.target.checked)} /> Approximate reference</label>
                <div className="ci-legend" aria-label="Legend">
                  <span><i className="ci-sw v" />Verified footprint</span>
                  <span><i className="ci-sw a" />Approximate point (ring is not to scale)</span>
                  <span><i className="ci-sw u" />Unmapped: listed, not drawn</span>
                </div>
              </div>
            )}
          </div>
          {base === "none" && (
            <div className="ci-float ci-empty-map" role="status">
              <h4><Icon name="map" size={16} />No basemap configured</h4>
              <p>Satellite and clean basemaps need a licensed tile provider; none is bundled. Set <code>VITE_SATELLITE_TILE_URL</code> or <code>VITE_CLEAN_TILE_URL</code> with its attribution in <code>dashboard/.env</code>.</p>
              <p>{footprints.length === 0 ? `No verified building outlines exist yet: ${unmapped} building${unmapped === 1 ? " is" : "s are"} unmapped. Only the approximate campus reference is shown.` : `${footprints.length} verified footprint(s) shown.`}</p>
              <span className="ci-meta">Sources on file: {dataset}. Details in Documents/CAMPUS_GEOGRAPHY.md.</span>
            </div>
          )}
        </div>

        {selected && (
          <aside className="ci-detail" aria-label={`Details for ${selected.name}`}>
            <div className="ci-detail-head">
              <div>
                <h3>{selected.name}</h3>
                <div style={{ marginTop: 6, display: "flex", gap: 6, flexWrap: "wrap" }}>
                  <MappingChip status={selected.status} mapped={selected.mapped} />
                  {selected.backendId != null ? <Chip tone="info">Building #{selected.backendId}</Chip> : <Chip>No backend record</Chip>}
                </div>
              </div>
              <button type="button" className="ci-icon-btn" onClick={() => setSelectedKey(null)} aria-label="Close details"><Icon name="close" /></button>
            </div>
            <div>
              <p className="ci-section-title">Live status</p>
              <BuildingSummary key={selected.key} campus={campus} row={selected} />
            </div>
            <div>
              <p className="ci-section-title">Mapping and source</p>
              <KV label="Geometry">{selected.mapped ? "Verified footprint" : selected.status === "APPROXIMATE" ? "Approximate point" : "None (unmapped)"}</KV>
              <KV label="Confidence">{selected.feature?.properties.confidence || "NONE"}</KV>
              <KV label="Source">{selected.feature?.properties.source_ids?.length ? selected.feature.properties.source_ids.map(sourceTitle).join(", ") : "None"}</KV>
              <KV label="Source date">{selected.feature?.properties.source_date || "—"}</KV>
              {selected.feature?.properties.notes && <p className="ci-meta">{selected.feature.properties.notes}</p>}
              {!selected.mapped && <p className="ci-meta">Location not mapped: no verified outline exists, so nothing is drawn.</p>}
            </div>
            <button type="button" className="ci-btn" onClick={() => onOpenProfile(selected)}>Open building profile <Icon name="chevron" size={14} /></button>
          </aside>
        )}
      </div>
    </div>
  );
}
