import { KV, Stat, State } from "./ui";
import { summariseBuilding, useZoneEnergy } from "./campusData";
import { fmt } from "./util";

function reasonFor(campus, row, key) {
  if (row.backendId == null) return "Not linked to a backend building";
  if (campus[key]?.ok === false) return campus[key].error;
  return undefined;
}

export default function BuildingSummary({ campus, row }) {
  const s = summariseBuilding(campus, row);
  const zoneIds = s.zones ? s.zones.map((z) => z.zone_id) : null;
  const energy = useZoneEnergy(zoneIds);
  const linked = row.backendId != null;
  return (
    <>
      <div className="ci-stats">
        <Stat label="Rooms" value={fmt(s.roomCount)} unavailableReason={reasonFor(campus, row, "zones")} sub={linked ? "registered zones" : undefined} />
        <Stat label="Occupancy" value={fmt(s.occupancy)} sub={s.occupancy !== undefined ? s.occupancyCoverage : undefined}
          unavailableReason={s.occupancy === undefined ? (s.occupancyCoverage || reasonFor(campus, row, "occupancy")) : undefined} />
        <Stat label="Device nodes"
          value={s.hwCounts ? Object.entries(s.hwCounts).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(", ") : s.hwEmpty ? "None" : undefined}
          unavailableReason={reasonFor(campus, row, "hardware")} sub={s.hwEmpty ? "no nodes report here" : undefined} />
        <Stat label="Power now"
          value={energy.status === "ok" ? `${fmt(energy.real + energy.simulated)} W` : energy.status === "none" ? "None" : undefined}
          sub={energy.status === "ok" ? `${energy.real > 0 ? `${fmt(energy.real)} W real` : "no real meter data"} · ${fmt(energy.simulated)} W simulated` : energy.status === "none" ? "no zones registered" : undefined}
          unavailableReason={energy.status === "error" ? energy.error : energy.status === "idle" ? "Loading…" : !linked ? "Not linked to a backend building" : campus.zones?.ok === false ? campus.zones.error : undefined} />
      </div>
      {s.occupancySim && <p className="ci-meta" role="status">Occupancy includes SIMULATED readings, not live hardware.</p>}
      {campus.loadedAt && <KV label="Last refreshed">{campus.loadedAt.toLocaleTimeString()}</KV>}
      {!linked && <State kind="unavailable" compact title="No backend record">No Building row carries this name, so live room, device and energy data cannot be shown.</State>}
      {linked && s.roomCount === 0 && <State kind="empty" compact title="No rooms yet">Create zones for this building in Smart Building.</State>}
    </>
  );
}
