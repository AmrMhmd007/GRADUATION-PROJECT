import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import inventoryRaw from "../../data/aiu-master-plan-inventory.json?raw";
import { Card, Chip, Icon, State } from "./ui";

// The original page image of the October 2020 master plan, shown unmodified.
// Numbers are placed beside each printed label (image space, not geography).
// The image is a local, git-ignored file (redistribution rights unconfirmed);
// without it this view falls back to a directory of the 23 labels.
const inventory = JSON.parse(inventoryRaw);
const IMAGE_URL = `${import.meta.env.BASE_URL}master-plan/aiu-master-plan-p6.jpg`;
const [IMG_W, IMG_H] = inventory.image.pixels;
const LABELS = inventory.facilities;
const GROUPS = inventory.groups;
const MAX_SCALE = 4;
const KIND = {
  leader: { text: "Leader line clearly reaches one block", tone: "ok" },
  shared_leader: { text: "One leader line serves two labels", tone: "warn" },
  cluster: { text: "Several labels point into one cluster", tone: "warn" },
  uncertain: { text: "Block not clearly identifiable", tone: "bad" },
};
const DISCLAIMER = "HISTORICAL MASTER PLAN — NOT GEOGRAPHICALLY VERIFIED";

function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }

function Directory({ query, selId, onPick, onQuery, compact }) {
  const q = query.trim().toLowerCase();
  const shown = LABELS.filter((l) => l.original_name.toLowerCase().includes(q));
  return (
    <Card title={`Facilities as printed (${LABELS.length})`} icon="building" className="ci-plan-dir">
      <div className="ci-search">
        <Icon name="search" size={15} />
        <input type="search" placeholder="Search labels…" value={query} onChange={(e) => onQuery(e.target.value)} aria-label="Search master plan labels" />
      </div>
      <p className="ci-meta" style={{ margin: "0 0 8px" }}>{inventory.grouping_note}</p>
      <div className="ci-plan-groups" data-compact={compact ? "true" : undefined}>
        {GROUPS.map((g) => {
          const items = shown.filter((l) => l.group === g.id);
          if (!items.length) return null;
          return (
            <section key={g.id} aria-label={g.label}>
              <h4 className="ci-plan-gh">{g.label}<span>{items.length}</span></h4>
              <p className="ci-meta ci-plan-gd">{g.description}</p>
              <ul className="ci-labels">
                {items.map((l) => (
                  <li key={l.id}>
                    <button type="button" className="ci-label-btn" aria-pressed={selId === l.id} onClick={() => onPick(l.id)}>
                      <span className="ci-label-inner">
                        <span className="ci-num" data-kind={l.association.kind}>{l.number}</span>
                        <span className="ci-label-text">
                          {l.original_name}
                          {l.association.kind !== "leader" && <span className="ci-label-flag" data-kind={l.association.kind}>{KIND[l.association.kind].text}</span>}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      {shown.length === 0 && <State kind="empty" compact title={`No label matches “${query}”`} />}
    </Card>
  );
}

export default function HistoricalMasterPlan() {
  const [imgState, setImgState] = useState("loading"); // loading | ok | missing
  const [selId, setSelId] = useState(null);
  const [query, setQuery] = useState("");
  const [showNums, setShowNums] = useState(true);
  const [view, setView] = useState({ s: 1, x: 0, y: 0 });
  const [drag, setDrag] = useState(null);
  const boxRef = useRef(null);
  const sel = LABELS.find((l) => l.id === selId) || null;
  const pick = useCallback((id) => setSelId((c) => (c === id ? null : id)), []);

  const limit = useCallback((v, el) => {
    const w = el.clientWidth, h = el.clientHeight;
    return { s: v.s, x: clamp(v.x, w - w * v.s, 0), y: clamp(v.y, h - h * v.s, 0) };
  }, []);
  const zoomAt = useCallback((factor, cx, cy) => {
    const el = boxRef.current;
    if (!el) return;
    setView((v) => {
      const s = clamp(v.s * factor, 1, MAX_SCALE);
      const k = s / v.s;
      return limit({ s, x: cx - (cx - v.x) * k, y: cy - (cy - v.y) * k }, el);
    });
  }, [limit]);
  const center = () => { const el = boxRef.current; return el ? [el.clientWidth / 2, el.clientHeight / 2] : [0, 0]; };
  const fit = () => setView({ s: 1, x: 0, y: 0 });

  const focus = (l) => {
    const el = boxRef.current;
    if (!el || imgState !== "ok") return;
    const s = Math.max(view.s, 2);
    const px = (l.image_xy_pct[0] / 100) * el.clientWidth, py = (l.image_xy_pct[1] / 100) * el.clientHeight;
    setView(limit({ s, x: el.clientWidth / 2 - px * s, y: el.clientHeight / 2 - py * s }, el));
  };
  const choose = (id) => { pick(id); const l = LABELS.find((x) => x.id === id); if (l && id !== selId) focus(l); };

  // Wheel zoom toward the cursor needs a non-passive listener.
  useEffect(() => {
    const el = boxRef.current;
    if (!el || imgState !== "ok") return undefined;
    const onWheel = (e) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [imgState, zoomAt]);

  const down = (e) => { if (e.target.closest("button")) return; e.currentTarget.setPointerCapture?.(e.pointerId); setDrag({ cx: e.clientX, cy: e.clientY, v: view }); };
  const move = (e) => { if (drag) setView(limit({ s: drag.v.s, x: drag.v.x + e.clientX - drag.cx, y: drag.v.y + e.clientY - drag.cy }, boxRef.current)); };
  const key = (e) => {
    const [cx, cy] = center();
    if (e.key === "+" || e.key === "=") zoomAt(1.25, cx, cy);
    else if (e.key === "-") zoomAt(1 / 1.25, cx, cy);
    else if (e.key === "0") fit();
    else if (e.key.startsWith("Arrow")) {
      e.preventDefault();
      const d = 60, dx = e.key === "ArrowLeft" ? d : e.key === "ArrowRight" ? -d : 0, dy = e.key === "ArrowUp" ? d : e.key === "ArrowDown" ? -d : 0;
      setView((v) => limit({ s: v.s, x: v.x + dx, y: v.y + dy }, boxRef.current));
    }
  };

  const inv = useMemo(() => inventory, []);
  const hasImage = imgState !== "missing";
  // Pins stay screen-sized but grow slightly with zoom so dense labels do not overlap at fit.
  const pinSize = Math.min(22, 13 + (view.s - 1) * 9);

  return (
    <div className="ci-root ci-stack">
      <div className="ci-plan-banner" role="note">
        <strong>{DISCLAIMER}</strong>
        <span>Source: AIU <em>Faculties &amp; Scientific Departments</em>, Vol. 2, October 2020 &middot; printed page 6 (PDF page 8). A planning document: not surveyed, no scale or north arrow, and nothing shown is confirmed built.</span>
      </div>

      <div className="ci-plan" data-image={hasImage}>
        {hasImage && (
          <div className="ci-plan-main">
            <div className="ci-plan-bar">
              <div className="ci-plan-legend" aria-label="Marker legend">
                <span><i className="ci-dot" data-kind="leader" />Clear leader</span>
                <span><i className="ci-dot" data-kind="shared_leader" />Shared leader or cluster</span>
                <span><i className="ci-dot" data-kind="uncertain" />Uncertain block</span>
              </div>
              <div className="ci-plan-tools">
                <label className="ci-toggle"><input type="checkbox" checked={showNums} onChange={(e) => setShowNums(e.target.checked)} /> Numbers</label>
                <button type="button" className="ci-icon-btn" onClick={() => zoomAt(1.25, ...center())} aria-label="Zoom in" title="Zoom in"><Icon name="plus" /></button>
                <button type="button" className="ci-icon-btn" onClick={() => zoomAt(1 / 1.25, ...center())} aria-label="Zoom out" title="Zoom out"><Icon name="minus" /></button>
                <button type="button" className="ci-icon-btn" onClick={fit} aria-label="Fit to view" title="Fit to view"><Icon name="fit" /></button>
              </div>
            </div>
            <div ref={boxRef} className="ci-plan-view" data-drag={!!drag} style={{ height: 0, paddingTop: `${(IMG_H / IMG_W) * 100}%` }} tabIndex={0}
              role="group" aria-label="Original master plan page. Drag to pan, scroll or plus and minus to zoom, 0 to fit."
              onPointerDown={down} onPointerMove={move} onPointerUp={() => setDrag(null)} onPointerLeave={() => setDrag(null)} onKeyDown={key}>
              <div className="ci-plan-layer" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.s})` }}>
                <img src={IMAGE_URL} alt="Original AIU master plan, printed page 6, with facility labels" width={IMG_W} height={IMG_H} draggable="false"
                  onLoad={() => setImgState("ok")} onError={() => setImgState("missing")} />
                {imgState === "ok" && showNums && LABELS.map((l) => (
                  <button key={l.id} type="button" className="ci-pin" data-kind={l.association.kind} aria-pressed={selId === l.id}
                    style={{ left: `${l.image_xy_pct[0]}%`, top: `${l.image_xy_pct[1]}%`, width: pinSize, height: pinSize, lineHeight: `${pinSize - 4}px`, fontSize: Math.max(7.5, pinSize * 0.47), transform: `translate(-50%, -50%) scale(${1 / view.s})` }}
                    aria-label={`Label ${l.number}: ${l.original_name}`} title={l.original_name} onClick={() => choose(l.id)}>{l.number}</button>
                ))}
              </div>
              {imgState === "loading" && <div className="ci-plan-loading" role="status">Loading the master plan page&hellip;</div>}
            </div>
            <div className="ci-plan-foot">
              <span>Original image, unmodified &middot; {IMG_W} &times; {IMG_H} px. Zooming past about 1.5&times; enlarges the source pixels; it reveals no extra detail.</span>
              <span>Numbers are reference numbers added here beside each printed label; they are not part of the original.</span>
            </div>
          </div>
        )}

        <div className="ci-plan-side">
          {imgState === "missing" && (
            <State kind="unavailable" title="Original page image not installed">
              The plan image is kept out of the repository because redistribution rights are unconfirmed. Without <code>dashboard/public/master-plan/aiu-master-plan-p6.jpg</code> the relative positions of the buildings cannot be reproduced, and none are invented. Showing the facilities directory only.
            </State>
          )}
          {sel && (
            <Card title={`Label ${sel.number}`}>
              <p className="ci-plan-sel">{sel.original_name}</p>
              <div className="ci-plan-chips">
                <Chip tone="info">{GROUPS.find((g) => g.id === sel.group).label}</Chip>
                <Chip tone={KIND[sel.association.kind].tone}>{KIND[sel.association.kind].text}</Chip>
                <Chip tone="warn">Planned, not confirmed built</Chip>
              </div>
              <p className="ci-meta" style={{ margin: "8px 0 0" }}>{sel.association.note} Printed on page {sel.document_page} of the document.</p>
            </Card>
          )}
          <Directory query={query} selId={selId} onPick={choose} onQuery={setQuery} compact={!hasImage} />
          <p className="ci-meta">{inv.leader_line_caveat}</p>
        </div>
      </div>
    </div>
  );
}
