import { Suspense, lazy, useState } from "react";
import CampusMap from "./CampusMap";
import DeviceFaultsAdmin from "./DeviceFaultsAdmin";
import FaceIdAdmin from "./FaceIdAdmin";
import OccupancyOverview from "./OccupancyOverview";
import { useCampusData } from "./campusData";
import { State } from "./ui";

// Leaflet and the plan sketch only load when their tab is opened.
const CampusIntelligence = lazy(() => import("./CampusIntelligence"));
const BuildingProfile = lazy(() => import("./BuildingProfile"));
const CampusTwinMap = lazy(() => import("./CampusTwinMap"));
const HistoricalMasterPlan = lazy(() => import("./HistoricalMasterPlan"));
const OccupancyIntelligence = lazy(() => import("./OccupancyIntelligence"));
const EnergyIntelligence = lazy(() => import("./EnergyIntelligence"));

const TABS = [
  { key: "overview", label: "Overview" },
  { key: "twin", label: "Campus Twin" },
  { key: "plan", label: "Historical Plan" },
  { key: "map", label: "Rooms Grid" },
  { key: "occupancy", label: "Occupancy" },
  { key: "occai", label: "Occupancy AI" },
  { key: "energy", label: "Energy AI" },
  { key: "faults", label: "Device Faults" },
  { key: "face", label: "Face ID" },
];

export default function PhysicalWorkspace({ onOpenRoomProfile }) {
  const [tab, setTab] = useState("overview");
  const [profile, setProfile] = useState(null);
  const campus = useCampusData();
  const open = (row) => setProfile(row);
  const loading = <State kind="loading" title="Loading…" />;
  return (
    <div className="ph-workspace">
      <div role="tablist" aria-label="Campus intelligence" className="ph-tabs">
        {TABS.map((t) => (
          <button
            key={t.key} type="button" role="tab" id={`ph-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls="ph-panel" className={tab === t.key ? "ph-tab active" : "ph-tab"} onClick={() => { setTab(t.key); setProfile(null); }}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div id="ph-panel" role="tabpanel" aria-labelledby={`ph-tab-${tab}`}>
        {profile ? (
          <Suspense fallback={loading}><BuildingProfile campus={campus} row={profile} onBack={() => setProfile(null)} /></Suspense>
        ) : (
          <>
            {tab === "overview" && <Suspense fallback={loading}><CampusIntelligence campus={campus} onOpenProfile={open} /></Suspense>}
            {tab === "twin" && <Suspense fallback={loading}><CampusTwinMap campus={campus} onOpenProfile={open} /></Suspense>}
            {tab === "plan" && <Suspense fallback={loading}><HistoricalMasterPlan /></Suspense>}
            {tab === "map" && <CampusMap onOpenRoomProfile={onOpenRoomProfile} />}
            {tab === "occupancy" && <OccupancyOverview />}
            {tab === "occai" && <Suspense fallback={loading}><OccupancyIntelligence /></Suspense>}
            {tab === "energy" && <Suspense fallback={loading}><EnergyIntelligence /></Suspense>}
            {tab === "faults" && <DeviceFaultsAdmin />}
            {tab === "face" && <FaceIdAdmin />}
          </>
        )}
      </div>
    </div>
  );
}
