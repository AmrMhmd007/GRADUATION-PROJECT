import { useMemo } from "react";
import { HealthPill, SourceBadge } from "./Badges";
import { buildBuildingIndex } from "./campusGeo";
import { summariseBuilding } from "./campusData";
import { Card, MappingChip, Stat, State } from "./ui";
import { fmt, fmtDateTime } from "./util";

// Campus-wide overview built only from existing endpoints. A failed or
// forbidden call renders as Unavailable with the reason, never as zero.
const EMPTY = [];

export default function CampusIntelligence({ campus, onOpenProfile }) {
  const backend = campus.buildings?.ok ? campus.buildings.v : EMPTY;
  const rows = useMemo(() => buildBuildingIndex(backend), [backend]);
  if (campus.loading) return <State kind="loading" title="Loading campus intelligence…" />;
  const why = (k) => (campus[k]?.ok === false ? campus[k].error : undefined);
  const occ = campus.occupancy?.ok ? campus.occupancy.v : null;
  const sum = campus.summary?.ok ? campus.summary.v : null;
  const energy = campus.energy?.ok ? campus.energy.v : null;
  const hw = campus.hardware?.ok ? campus.hardware.v : null;
  const hwCounts = hw ? hw.reduce((m, h) => ({ ...m, [h.status]: (m[h.status] || 0) + 1 }), {}) : null;
  const simRooms = occ ? occ.buildings.flatMap((b) => b.floors.flatMap((f) => f.rooms)).filter((r) => r.occupancy.source === "SIMULATED").length : 0;
  const logs = campus.logs?.ok ? campus.logs.v : null;

  return (
    <div className="ci-root ci-stack">
      <Card title="Campus overview" icon="map" actions={<button type="button" className="ci-btn ghost" onClick={campus.reload}>Refresh</button>}>
        <div className="ci-stats">
          <Stat label="Buildings" value={campus.buildings?.ok ? fmt(backend.length) : undefined} unavailableReason={why("buildings")} sub="backend records" />
          <Stat label="Mapped" value={fmt(rows.filter((r) => r.mapped).length)} sub={`of ${rows.length} listed · verified footprints`} />
          <Stat label="Rooms" value={campus.zones?.ok ? fmt(campus.zones.v.length) : undefined} unavailableReason={why("zones")} sub="registered zones" />
          <Stat label="Devices on" value={sum ? fmt(sum.devices_on) : undefined} unavailableReason={why("summary")} sub={sum ? `${sum.devices_off} off` : undefined} />
        </div>
        {campus.loadedAt && <p className="ci-meta" style={{ margin: "10px 0 0" }}>Refreshed {campus.loadedAt.toLocaleTimeString()} · updates every 30 s</p>}
      </Card>

      <Card title="Buildings" icon="building">
        {rows.length === 0 ? (
          <State kind="empty" title="No buildings">{campus.buildings?.ok === false ? `Backend buildings unavailable: ${campus.buildings.error}` : "Add buildings in Smart Building."}</State>
        ) : (
          <div className="ci-scroll">
            <table className="ci-table">
              <thead><tr><th>Building</th><th>Mapping</th><th>Rooms</th><th>Occupancy</th><th /></tr></thead>
              <tbody>
                {rows.map((r) => {
                  const s = summariseBuilding(campus, r);
                  return (
                    <tr key={r.key}>
                      <td><strong>{r.name}</strong>{r.backendId == null && <div className="ci-meta">Dataset entry · no backend record</div>}</td>
                      <td><MappingChip status={r.status} mapped={r.mapped} /></td>
                      <td>{s.roomCount === undefined ? <em className="ci-meta">Unavailable</em> : s.roomCount}</td>
                      <td>{s.occupancy === undefined ? <em className="ci-meta" title={s.occupancyCoverage}>Unavailable</em> : s.occupancy}</td>
                      <td>{r.backendId != null && <button type="button" className="ci-btn ghost" onClick={() => onOpenProfile(r)}>Profile</button>}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="ci-grid2">
        <Card title="Rooms and occupancy" icon="users">
          {occ ? (
            <>
              <div className="ci-stats">
                <Stat label="People counted" value={fmt(occ.campus.total_people)} sub="rooms with a live count" />
                <Stat label="Occupied rooms" value={fmt(occ.campus.occupied_rooms)} />
                <Stat label="Rooms reporting" value={`${occ.campus.rooms_with_live_count} / ${occ.campus.rooms_total}`} />
              </div>
              {simRooms > 0 && <p className="ci-meta" role="status"><SourceBadge source="SIMULATED" /> {simRooms} room(s) report simulated counts, not live hardware.</p>}
            </>
          ) : <State kind="unavailable" title="Occupancy unavailable">{why("occupancy")}</State>}
        </Card>

        <Card title="Device health" icon="cpu">
          {hw ? (
            hw.length === 0 ? <State kind="empty" compact title="No hardware nodes report yet" /> : (
              <ul className="ci-list">
                {Object.entries(hwCounts).map(([k, v]) => <li key={k}><HealthPill state={k} /><strong>{v}</strong></li>)}
              </ul>
            )
          ) : <State kind="unavailable" title="Hardware health unavailable">{why("hardware")}</State>}
          {sum && <p className="ci-meta" style={{ margin: "10px 0 0" }}>{sum.devices_on} devices on · {sum.devices_off} off · {sum.critical_devices_on} critical on</p>}
        </Card>

        <Card title="Automation activity" icon="gear">
          {logs ? (
            logs.length === 0 ? <State kind="empty" compact title="No automation decisions recorded" /> : (
              <ul className="ci-list">
                {logs.map((l) => (
                  <li key={l.log_id}><span><strong>{l.zone_name || "Campus"}</strong> · {l.decision}<div className="ci-meta">{l.reason || "no reason recorded"}</div></span><span className="ci-meta">{fmtDateTime(l.created_at)}</span></li>
                ))}
              </ul>
            )
          ) : <State kind="unavailable" title="Automation log unavailable">{why("logs")}</State>}
        </Card>

        <Card title="Energy" icon="bolt">
          {energy ? (
            <>
              <div className="ci-stats">
                <Stat label="Real power" value={energy.real_watts > 0 ? `${fmt(energy.real_watts)} W` : "None"} sub={energy.real_watts > 0 ? "metered" : "no real meter readings"} />
                <Stat label="Simulated power" value={`${fmt(energy.simulated_watts)} W`} sub="not hardware" />
              </div>
              {sum && <p className="ci-meta" style={{ margin: "10px 0 0" }}>Estimated savings: {fmt(sum.energy_saved_watts_estimate)} W (ESTIMATE from rated power, not measured).</p>}
            </>
          ) : <State kind="unavailable" title="Energy unavailable">{why("energy")}</State>}
        </Card>
      </div>
    </div>
  );
}
