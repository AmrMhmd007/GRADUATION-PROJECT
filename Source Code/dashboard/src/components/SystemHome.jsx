import { resultTone } from "./resultTone";
import { parseUtc } from "./physical/util";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Card, MetricCard, PageHeader, StatusBadge, Button } from "../ui";
import Icon from "../ui/Icon";
import SetupChecklist from "./SetupChecklist";
import LiveNow from "./LiveNow";

// Level 1 of the navigation hierarchy — System Home / Command Hub. The first
// thing an admin sees after login: a real-data operational overview, plus
// the same domain choice as before (now "workspace cards"), plus a handful
// of quick actions to specific real destinations. Dashboard.jsx is still the
// only place that reads/writes the URL hash — `domains`, `onSelect`, and
// `onSelectTab` are the same navigation functions it already had; this
// component owns no navigation state of its own.
//
// Every number/timestamp/status here comes from a real backend endpoint —
// never invented, never hardcoded:
//   - GET /api/command-center/summary  -> door status, recent access events,
//     active overrides, anomaly indicators, alerts (same endpoint
//     CommandCenter.jsx already uses)
//   - GET /api/faculties                -> academic org totals (same
//     aggregation AcademicOverview.jsx already does over the same list)
//   - GET /api/automation/summary       -> zone occupancy (same endpoint
//     SmartBuildingDashboard.jsx's own header already uses)
//   - GET /api/hardware-health          -> device health buckets (same
//     endpoint + bucket logic CommandCenter.jsx's Device Health section uses)
// Fetched once when Home mounts (React unmounts this component when
// navigating away, per Dashboard.jsx's `activeTab === "home"` guard) rather
// than polled on an interval — Home is a landing/overview screen, not a
// live operations console like Command Center, so a fresh snapshot on every
// visit is enough and avoids adding a fifth interval timer to the app.
// doors/alerts/buildings are NOT re-fetched here — Dashboard.jsx already
// polls/loads those for the rest of the app, so they arrive as props.
function timeAgo(iso) {
  const seconds = Math.max(0, Math.floor((Date.now() - parseUtc(iso).getTime()) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return parseUtc(iso).toLocaleDateString();
}

const INVESTIGATION_LABEL = { open: "Open", under_review: "Under review", resolved: "Resolved" };

export default function SystemHome({
  domains,
  onSelect,
  onSelectTab,
  onInvestigateEvent,
  onGo,
  doorCount,
  unresolvedAlertCount,
  buildingCount,
}) {
  const [summary, setSummary] = useState(null); // command-center summary
  const [faculties, setFaculties] = useState(null);
  const [automation, setAutomation] = useState(null);
  const [health, setHealth] = useState(null);
  const [energy, setEnergy] = useState(undefined); // undefined = loading, null = unavailable
  const [energyErr, setEnergyErr] = useState(null);
  const [loadErr, setLoadErr] = useState(null);
  const [loadedAt, setLoadedAt] = useState(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [core, en] = await Promise.allSettled([
        Promise.all([api.getCommandCenterSummary(), api.listFaculties(), api.getAutomationSummary(), api.listHardwareHealth()]),
        // Phase 3B read-only endpoint; scoped admins are refused by the server, which shows as Unavailable.
        api.energyIntelCurrent(),
      ]);
      if (cancelled) return;
      if (core.status === "fulfilled") {
        const [summaryData, facultyList, automationSummary, healthList] = core.value;
        setSummary(summaryData);
        setFaculties(facultyList);
        setAutomation(automationSummary);
        setHealth(healthList);
        setLoadErr(null);
        setLoadedAt(new Date());
      } else {
        setLoadErr(core.reason?.message || "request failed");
      }
      setEnergy(en.status === "fulfilled" ? en.value : null);
      setEnergyErr(en.status === "rejected" ? (en.reason?.message || "request failed") : null);
    })();
    return () => { cancelled = true; };
  }, []);

  const ds = summary?.door_status;
  const alertItems = summary?.alerts?.available ? summary.alerts.items : [];
  const underInvestigation = summary
    ? summary.recent_events.filter((e) => e.investigation_status && e.investigation_status !== "resolved").length
    : null;
  const collegeCount = faculties ? faculties.length : null;
  const departmentCount = faculties ? faculties.reduce((sum, c) => sum + (c.departments_count || 0), 0) : null;
  const online = health ? health.filter((h) => h.status === "ONLINE").length : null;
  const attention = summary
    ? summary.active_overrides.length > 0 || summary.anomaly_indicators.length > 0 || alertItems.length > 0 || unresolvedAlertCount > 0
    : null;

  const energyKw = energy && energy.known_total_w != null ? (energy.known_total_w / 1000).toFixed(2) : null;
  const energySource = energy?.provenance && ["REAL", "SIMULATED", "MIXED"].includes(energy.provenance) ? energy.provenance : null;

  function workspaceMeta(key) {
    if (key === "command") return summary ? (attention ? "Attention required" : "Nominal") : null;
    if (key === "security") return `${doorCount} door${doorCount === 1 ? "" : "s"}`;
    if (key === "smart") return automation ? `${automation.zones_occupied}/${automation.zones_total} zones occupied` : null;
    if (key === "academic") return collegeCount != null ? `${collegeCount} college${collegeCount === 1 ? "" : "s"} · ${departmentCount} dept.` : null;
    return null;
  }

  return (
    <div className="home">
      <PageHeader
        title="Campus overview"
        subtitle="Access control, smart building automation and campus intelligence. Live values come from the platform APIs; simulated data is labelled."
        meta={(
          <>
            <StatusBadge tone="muted">Scope: all campus</StatusBadge>
            {attention == null
              ? <StatusBadge tone="muted">{loadErr ? "Status unknown" : "Checking…"}</StatusBadge>
              : <StatusBadge tone={attention ? "warn" : "ok"} dot>{attention ? "Attention required" : "Nominal"}</StatusBadge>}
            {loadedAt && <span className="muted" style={{ fontSize: 12 }}>Updated {loadedAt.toLocaleTimeString()}</span>}
          </>
        )}
      />

      <LiveNow />

      <SetupChecklist onGo={onGo || ((k) => onSelectTab(k.split(":")[0]))} />

      {loadErr && <div className="form-error" style={{ marginBottom: 12 }}>Some overview data couldn't be loaded: {loadErr}</div>}

      <div className="home-kpis">
        <MetricCard icon="bolt" label="Energy (now)" value={energyKw} unit=" kW" source={energySource}
          unavailableReason={energy === undefined ? "Loading…" : energy === null ? `Energy data could not be loaded (${String(energyErr || "request failed").slice(0, 80)})` : "No fresh power readings"}
          sub={energy ? `${energy.devices_counted} metered, ${energy.devices_unknown_or_stale} unknown or stale` : undefined}
          onClick={() => onSelectTab("physical")} />
        <MetricCard icon="users" label="Zones occupied" value={automation ? `${automation.zones_occupied}/${automation.zones_total}` : null}
          unavailableReason={loadErr ? "Unavailable" : "Loading…"} onClick={() => onSelectTab("smart")} />
        <MetricCard icon="cpu" label="Devices online" value={health && health.length ? `${online}/${health.length}` : null}
          unavailableReason={health && health.length === 0 ? "No hardware has reported a heartbeat yet" : loadErr ? "Unavailable" : "Loading…"}
          tone={health && health.length && online < health.length ? "warn" : undefined} onClick={() => onSelectTab("smart")} />
        <MetricCard icon="alert" label="Unresolved alerts" value={loadErr ? null : unresolvedAlertCount} unavailableReason="Couldn't refresh; last known value hidden" tone={loadErr ? undefined : unresolvedAlertCount > 0 ? "bad" : "ok"}
          onClick={() => onSelectTab("command")} />
      </div>

      <div className="home-grid">
        <div className="home-col">
          <Card title="Campus status" icon="activity" dense>
            <ul className="home-status-list">
              <li><span>Access control</span><StatusBadge tone={ds ? (ds.available ? "ok" : "warn") : "muted"}>{ds ? (ds.available ? "Available" : ds.reason || "Unavailable") : "Loading…"}</StatusBadge></li>
              <li><span>Hardware health</span>{!health ? <StatusBadge>{loadErr ? "Unknown" : "Loading…"}</StatusBadge> : health.length === 0 ? <StatusBadge>No data</StatusBadge> : <StatusBadge tone={online === health.length ? "ok" : "warn"}>{online} online / {health.length} reporting</StatusBadge>}</li>
              <li><span>Automation engine</span><StatusBadge tone={automation ? "ok" : "muted"}>{automation ? `Active · ${automation.zones_total} zone${automation.zones_total === 1 ? "" : "s"}` : "Loading…"}</StatusBadge></li>
              <li><span>Doors monitored</span><strong>{doorCount}</strong></li>
              <li><span>Buildings</span><strong>{buildingCount}</strong></li>
              <li><span>Open investigations</span><strong>{underInvestigation ?? "—"}</strong></li>
            </ul>
            {health && health.length === 0 && <p className="hint">No hardware node has reported a heartbeat yet; this fills in once real devices send telemetry.</p>}
          </Card>

          <Card title="Recent access activity" icon="door" dense actions={<Button size="sm" variant="ghost" onClick={() => onSelectTab("events")}>All events</Button>}>
            {!summary ? <p className="muted">{loadErr ? "Recent activity unavailable." : "Loading recent activity…"}</p>
              : summary.recent_events.length === 0 ? <p className="muted">No access events recorded yet.</p> : (
              <ul className="home-feed">
                {summary.recent_events.slice(0, 7).map((e) => (
                  <li key={e.event_id}>
                    <StatusBadge tone={resultTone(e.result)} size="xs">{e.result}</StatusBadge>
                    <span className="home-feed-main"><strong>{e.door_name || `Door #${e.door_id}`}</strong> <span className="muted">{e.user_name || "Unresolved credential"} · {e.method}</span></span>
                    {e.investigation_status && <StatusBadge tone="warn" size="xs">{INVESTIGATION_LABEL[e.investigation_status] || e.investigation_status}</StatusBadge>}
                    <time className="muted">{timeAgo(e.event_time)}</time>
                    {onInvestigateEvent && <button type="button" className="link-button" style={{ padding: 0 }} onClick={() => onInvestigateEvent(e.event_id)}>Investigate</button>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="home-col">
          <Card title="Active alerts" icon="bell" dense actions={<Button size="sm" variant="ghost" onClick={() => onSelectTab("command")}>Command Center</Button>}>
            {!summary ? <p className="muted">{loadErr ? "Unavailable." : "Loading…"}</p>
              : !summary.alerts.available ? <p className="muted">{summary.alerts.reason}</p>
              : alertItems.length === 0 ? <p className="muted">No unresolved alerts.</p> : (
              <ul className="home-feed">
                {alertItems.slice(0, 6).map((a) => (
                  <li key={a.alert_id}>
                    <StatusBadge tone={a.severity === "CRITICAL" ? "bad" : "warn"} size="xs">{a.severity || "ALERT"}</StatusBadge>
                    <span className="home-feed-main">{a.door_name || (a.door_id ? `Door #${a.door_id}` : "System")} <span className="muted">{a.type.replace(/_/g, " ")}</span></span>
                    <time className="muted">{timeAgo(a.alert_time)}</time>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Insights" icon="cpu" dense actions={<Button size="sm" variant="ghost" onClick={() => onSelectTab("physical")}>Open</Button>}>
            <p className="muted" style={{ marginTop: 0 }}>Occupancy and energy intelligence run inside Campus Intelligence. Their outputs are advisory and are labelled REAL, SIMULATED or MIXED there.</p>
            <ul className="home-status-list">
              <li><span>Metered devices (fresh)</span><strong>{energy ? energy.devices_counted : "—"}</strong></li>
              <li><span>Unknown or stale devices</span><strong>{energy ? energy.devices_unknown_or_stale : "—"}</strong></li>
              <li><span>Power data source</span>{energySource ? <StatusBadge tone={energySource === "REAL" ? "ok" : "warn"} size="xs">{energySource}</StatusBadge> : <StatusBadge>None</StatusBadge>}</li>
            </ul>
          </Card>

          <Card title="Workspaces" icon="layers" dense>
            <div className="home-ws">
              {domains.map((d) => (
                <button key={d.key} type="button" className="home-ws-item" onClick={() => onSelect(d)}>
                  <Icon name={d.icon} size={15} />
                  <span><strong>{d.label}</strong>{workspaceMeta(d.key) && <small>{workspaceMeta(d.key)}</small>}</span>
                  <Icon name="chevron" size={13} />
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
