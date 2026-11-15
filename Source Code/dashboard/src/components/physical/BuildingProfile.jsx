import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { HealthPill, SourceBadge } from "./Badges";
import { SOURCES, sourceTitle } from "./campusGeo";
import { summariseBuilding, useZoneEnergy } from "./campusData";
import { Card, Chip, Icon, KV, MappingChip, State, Tabs } from "./ui";
import { fmt, fmtDateTime } from "./util";

const TABS = [
  { key: "overview", label: "Overview" }, { key: "rooms", label: "Rooms" }, { key: "sensors", label: "Sensors" },
  { key: "devices", label: "Devices" }, { key: "occupancy", label: "Occupancy" }, { key: "energy", label: "Energy" },
  { key: "automation", label: "Automation events" }, { key: "mapping", label: "Mapping and source" },
];
const settle = (p) => p.then((v) => ({ ok: true, v }), (e) => ({ ok: false, error: e?.message || "Request failed" }));

// Per-building detail reuses existing endpoints and filters to this
// building's zones client-side; nothing is derived or invented.
function useDetail(zoneIds) {
  const key = zoneIds ? zoneIds.join(",") : null;
  const [d, setD] = useState({ loading: true });
  useEffect(() => {
    let alive = true;
    if (key == null) { Promise.resolve().then(() => alive && setD({ loading: false })); return () => { alive = false; }; }
    const ids = key ? key.split(",").map(Number) : [];
    Promise.all([
      settle(api.listSensors()), settle(Promise.all(ids.map((id) => api.listZoneDevices(id))).then((x) => x.flat())),
      settle(api.listAutomationLogs(null, 200)),
    ]).then(([sensors, devices, logs]) => {
      if (!alive) return;
      setD({
        loading: false, devices,
        sensors: sensors.ok ? { ok: true, v: sensors.v.filter((s) => ids.includes(s.zone_id)) } : sensors,
        logs: logs.ok ? { ok: true, v: logs.v.filter((l) => ids.includes(l.zone_id)) } : logs,
      });
    });
    return () => { alive = false; };
  }, [key]);
  return d;
}

const Unavail = ({ r, what }) => <State kind="unavailable" title={`${what} unavailable`}>{r?.error || "Not linked to a backend building."}</State>;

export default function BuildingProfile({ campus, row, onBack }) {
  const [tab, setTab] = useState("overview");
  const s = summariseBuilding(campus, row);
  const zoneIds = s.zones ? s.zones.map((z) => z.zone_id) : null;
  const detail = useDetail(zoneIds);
  const energy = useZoneEnergy(zoneIds);
  const p = row.feature?.properties;
  const zoneName = (id) => s.zones?.find((z) => z.zone_id === id)?.name || `Zone ${id}`;

  return (
    <div className="ci-root ci-stack">
      <div className="ci-crumbs">
        <button type="button" className="ci-btn ghost" onClick={onBack}><Icon name="back" size={14} /> Back</button>
        <span>Campus intelligence / Buildings</span>
      </div>
      <div className="ci-profile-head">
        <h2>{row.name}</h2>
        <MappingChip status={row.status} mapped={row.mapped} />
        {row.backendId != null ? <Chip tone="info">Building #{row.backendId}</Chip> : <Chip>No backend record</Chip>}
      </div>
      <Tabs tabs={TABS} value={tab} onChange={setTab} label="Building profile sections" />

      {tab === "overview" && (
        <Card title="Overview" icon="building">
          <div className="ci-stats">
            <div className="ci-stat"><span className="ci-stat-label">Rooms</span>{s.roomCount === undefined ? <strong className="ci-stat-na">Unavailable</strong> : <strong>{s.roomCount}</strong>}</div>
            <div className="ci-stat"><span className="ci-stat-label">Occupancy</span>{s.occupancy === undefined ? <strong className="ci-stat-na">Unavailable</strong> : <strong>{s.occupancy}</strong>}<span className="ci-stat-sub">{s.occupancyCoverage}</span></div>
            <div className="ci-stat"><span className="ci-stat-label">Sensors</span>{detail.sensors?.ok ? <strong>{detail.sensors.v.length}</strong> : <strong className="ci-stat-na">{detail.loading ? "Loading…" : "Unavailable"}</strong>}</div>
            <div className="ci-stat"><span className="ci-stat-label">Devices</span>{detail.devices?.ok ? <strong>{detail.devices.v.length}</strong> : <strong className="ci-stat-na">{detail.loading ? "Loading…" : "Unavailable"}</strong>}</div>
          </div>
          {row.backendId == null && <State kind="unavailable" compact title="No backend record">No Building row carries this name, so live data cannot be shown. Records are never created or renamed from this view.</State>}
        </Card>
      )}

      {tab === "rooms" && (
        <Card title="Rooms" icon="building">
          {!s.zones ? <Unavail r={campus.zones} what="Rooms" /> : s.zones.length === 0 ? <State kind="empty" title="No rooms registered">Create zones for this building in Smart Building.</State> : (
            <div className="ci-scroll"><table className="ci-table">
              <thead><tr><th>Room</th><th>Floor</th><th>Type</th><th>Door</th><th>Capacity</th><th>Health</th></tr></thead>
              <tbody>{s.zones.map((z) => {
                const room = s.rooms?.find((r) => r.zone_id === z.zone_id);
                return (<tr key={z.zone_id}><td><strong>{z.name}</strong></td><td>{z.floor || "—"}</td><td>{z.zone_type}</td><td>{z.door_code || "—"}</td>
                  <td>{z.capacity ?? "—"}</td><td>{room ? <HealthPill state={room.health} /> : <em className="ci-meta">Unavailable</em>}</td></tr>);
              })}</tbody>
            </table></div>
          )}
        </Card>
      )}

      {tab === "sensors" && (
        <Card title="Sensors" icon="cpu">
          {detail.loading ? <State kind="loading" /> : !detail.sensors ? <Unavail what="Sensors" /> : !detail.sensors.ok ? <Unavail r={detail.sensors} what="Sensors" /> :
            detail.sensors.v.length === 0 ? <State kind="empty" title="No sensors in this building" /> : (
              <div className="ci-scroll"><table className="ci-table">
                <thead><tr><th>Type</th><th>Room</th><th>Status</th><th>Last seen</th><th>Source</th></tr></thead>
                <tbody>{detail.sensors.v.map((x) => (<tr key={x.sensor_id}><td>{x.sensor_type}</td><td>{zoneName(x.zone_id)}</td><td><HealthPill state={(x.status || "unknown").toUpperCase()} /></td>
                  <td>{fmtDateTime(x.last_seen)}</td><td><SourceBadge source={x.data_source} /></td></tr>))}</tbody>
              </table></div>
            )}
        </Card>
      )}

      {tab === "devices" && (
        <Card title="Devices" icon="cpu">
          {detail.loading ? <State kind="loading" /> : !detail.devices ? <Unavail what="Devices" /> : !detail.devices.ok ? <Unavail r={detail.devices} what="Devices" /> :
            detail.devices.v.length === 0 ? <State kind="empty" title="No devices in this building" /> : (
              <div className="ci-scroll"><table className="ci-table">
                <thead><tr><th>Device</th><th>Type</th><th>Room</th><th>State</th><th>Criticality</th><th>Power</th></tr></thead>
                <tbody>{detail.devices.v.map((x) => (<tr key={x.device_id}><td><strong>{x.name}</strong></td><td>{x.type}</td><td>{zoneName(x.zone_id)}</td><td>{x.status ? "On" : "Off"}</td><td>{x.criticality}</td>
                  <td>{x.current_power == null ? <em className="ci-meta">Unavailable</em> : <>{fmt(x.current_power)} W <SourceBadge source={x.power_source} /></>}</td></tr>))}</tbody>
              </table></div>
            )}
        </Card>
      )}

      {tab === "occupancy" && (
        <Card title="Occupancy" icon="users">
          {!s.occ ? <Unavail r={campus.occupancy} what="Occupancy" /> : s.occ.length === 0 ? <State kind="empty" title="No rooms registered" /> : (
            <div className="ci-scroll"><table className="ci-table">
              <thead><tr><th>Room</th><th>People</th><th>Capacity</th><th>Updated</th><th>Source</th></tr></thead>
              <tbody>{s.occ.map((r) => (<tr key={r.zone_id}><td><strong>{r.room}</strong></td>
                <td>{r.occupancy.state === "UNAVAILABLE" ? <em className="ci-meta" title={r.occupancy.reason}>Unavailable</em> : r.occupancy.count}</td>
                <td>{r.occupancy.capacity ?? "—"}</td><td>{fmtDateTime(r.occupancy.last_updated)}</td><td><SourceBadge source={r.occupancy.source} /></td></tr>))}</tbody>
            </table></div>
          )}
        </Card>
      )}

      {tab === "energy" && (
        <Card title="Energy" icon="bolt">
          {energy.status === "ok" ? (
            <div className="ci-stats">
              <div className="ci-stat"><span className="ci-stat-label">Real power</span><strong>{energy.real > 0 ? `${fmt(energy.real)} W` : "None"}</strong><span className="ci-stat-sub">{energy.real > 0 ? "metered" : "no real meter readings"}</span></div>
              <div className="ci-stat"><span className="ci-stat-label">Simulated power</span><strong>{fmt(energy.simulated)} W</strong><span className="ci-stat-sub">not hardware</span></div>
              <div className="ci-stat"><span className="ci-stat-label">Devices on</span><strong>{energy.devicesOn}</strong></div>
            </div>
          ) : energy.status === "error" ? <Unavail r={{ error: energy.error }} what="Energy" /> : energy.status === "unavailable" ? <Unavail r={campus.zones?.ok === false ? campus.zones : undefined} what="Energy" /> : energy.status === "none" ? <State kind="empty" title="No rooms, so no energy data" /> : <State kind="loading" />}
        </Card>
      )}

      {tab === "automation" && (
        <Card title="Automation events" icon="gear">
          {detail.loading ? <State kind="loading" /> : !detail.logs ? <Unavail what="Automation log" /> : !detail.logs.ok ? <Unavail r={detail.logs} what="Automation log" /> :
            detail.logs.v.length === 0 ? <State kind="empty" title="No automation decisions for this building" /> : (
              <ul className="ci-list">{detail.logs.v.slice(0, 30).map((l) => (
                <li key={l.log_id}><span><strong>{zoneName(l.zone_id)}</strong> · {l.decision}<div className="ci-meta">{l.reason || "no reason recorded"}</div></span><span className="ci-meta">{fmtDateTime(l.created_at)}</span></li>))}</ul>
            )}
          <p className="ci-meta" style={{ marginBottom: 0 }}>Most recent 200 campus decisions, filtered to this building.</p>
        </Card>
      )}

      {tab === "mapping" && (
        <Card title="Mapping and source" icon="map">
          <KV label="Geometry status">{row.mapped ? "Verified footprint" : row.status === "APPROXIMATE" ? "Approximate point" : "Unmapped (no geometry)"}</KV>
          <KV label="Confidence">{p?.confidence || "NONE"}</KV>
          <KV label="Source date">{p?.source_date || "—"}</KV>
          <KV label="Sources">{p?.source_ids?.length ? p.source_ids.map(sourceTitle).join(", ") : "None on file"}</KV>
          <KV label="Floor plans">{p?.floor_plan_refs?.length ? p.floor_plan_refs.join(", ") : "None referenced"}</KV>
          {p?.notes && <p className="ci-meta">{p.notes}</p>}
          <p className="ci-meta">Dataset register: {SOURCES.map((x) => x.title).join("; ")}.</p>
        </Card>
      )}
    </div>
  );
}
