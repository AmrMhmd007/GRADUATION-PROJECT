import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../api/client";

// One shared, polled load of the existing read endpoints. Every field is
// {ok:true, v} or {ok:false, error}: a failed or forbidden call becomes an
// explicit "Unavailable" in the UI, never a zero.
const settle = (p) => p.then((v) => ({ ok: true, v }), (e) => ({ ok: false, error: (e && e.message) || "Request failed" }));

export function useCampusData(pollMs = 30000) {
  const [data, setData] = useState({ loading: true });
  const alive = useRef(true);
  const load = useCallback(async () => {
    const [buildings, zones, campusMap, hardware, occupancy, summary, energy, logs] = await Promise.all([
      settle(api.listBuildings()), settle(api.listZones()), settle(api.campusMap()), settle(api.listHardwareHealth()),
      settle(api.occupancyOverview()), settle(api.getAutomationSummary()), settle(api.energyCurrent()),
      settle(api.listAutomationLogs(null, 8)),
    ]);
    if (alive.current) setData({ loading: false, loadedAt: new Date(), buildings, zones, campusMap, hardware, occupancy, summary, energy, logs });
  }, []);
  useEffect(() => {
    alive.current = true;
    load();
    const id = setInterval(load, pollMs);
    return () => { alive.current = false; clearInterval(id); };
  }, [load, pollMs]);
  return { ...data, reload: load };
}

// Per-building slices of the shared data. Matching is by the backend's own
// building_id (zones) or building name (read models); nothing is guessed.
export function zonesOf(campus, row) {
  if (!row || row.backendId == null || !campus.zones?.ok) return null;
  return campus.zones.v.filter((z) => z.building_id === row.backendId);
}

export function roomsOf(campus, row) {
  if (!row?.backendName || !campus.campusMap?.ok) return null;
  const b = campus.campusMap.v.buildings.find((x) => x.name === row.backendName);
  return b ? b.floors.flatMap((f) => f.rooms.map((r) => ({ ...r, floor: f.floor }))) : [];
}

export function occupancyOf(campus, row) {
  if (!row?.backendName || !campus.occupancy?.ok) return null;
  const b = campus.occupancy.v.buildings.find((x) => x.name === row.backendName);
  return b ? b.floors.flatMap((f) => f.rooms.map((r) => ({ ...r, floor: f.floor }))) : [];
}

export function hardwareOf(campus, zoneIds) {
  if (!zoneIds || !campus.hardware?.ok) return null;
  return campus.hardware.v.filter((h) => zoneIds.includes(h.zone_id));
}

// Energy for a set of zones: the existing /api/energy/current is per zone, so
// sum the REAL and SIMULATED parts separately and keep them apart.
export function useZoneEnergy(zoneIds) {
  // null = zones unknown (unlinked building or failed call) -> "unavailable";
  // [] = known to have no rooms -> "none". The two must never be conflated.
  const key = zoneIds == null ? null : zoneIds.join(",");
  const [state, setState] = useState({ status: "idle" });
  useEffect(() => {
    let alive = true;
    if (key === null) { Promise.resolve().then(() => alive && setState({ status: "unavailable" })); return () => { alive = false; }; }
    const ids = key ? key.split(",").map(Number) : [];
    if (ids.length === 0) { Promise.resolve().then(() => alive && setState({ status: "none" })); return () => { alive = false; }; }
    Promise.all(ids.map((id) => api.energyCurrent(id))).then(
      (rows) => alive && setState({
        status: "ok", at: new Date(),
        real: rows.reduce((s, r) => s + r.real_watts, 0), simulated: rows.reduce((s, r) => s + r.simulated_watts, 0),
        devicesOn: rows.reduce((s, r) => s + r.devices_on, 0),
      }),
      (e) => alive && setState({ status: "error", error: e.message }),
    );
    return () => { alive = false; };
  }, [key]);
  return state;
}

// Live figures for one building, always from existing read models. Anything
// the API cannot give for this user or building is shown as Unavailable.
export function summariseBuilding(campus, row) {
  const zones = zonesOf(campus, row);
  const rooms = roomsOf(campus, row);
  const occ = occupancyOf(campus, row);
  const hw = hardwareOf(campus, zones ? zones.map((z) => z.zone_id) : null);
  const out = { zones, rooms, occ, hw };
  out.roomCount = zones ? zones.length : undefined;
  if (occ && occ.length) {
    const counted = occ.filter((r) => r.occupancy.state !== "UNAVAILABLE" && r.occupancy.count != null);
    out.occupancy = counted.length ? counted.reduce((s, r) => s + r.occupancy.count, 0) : undefined;
    out.occupancyCoverage = `${counted.length} of ${occ.length} rooms reporting`;
    out.occupancySim = counted.some((r) => r.occupancy.source === "SIMULATED");
  } else {
    out.occupancy = undefined;
    out.occupancyCoverage = occ ? "No rooms registered" : campus.occupancy?.ok === false ? campus.occupancy.error : "Not linked to a backend building";
  }
  if (hw && hw.length) {
    out.hwCounts = hw.reduce((m, h) => ({ ...m, [h.status]: (m[h.status] || 0) + 1 }), {});
  }
  out.hwEmpty = hw && hw.length === 0;
  return out;
}
