# Campus geography: data model, sources and licensing

*Phase 2A, 2026-11-15, branch `feature/campus-digital-twin`. Status: foundation only. **No verified building outline exists yet.** Not browser-verified; see sections 13-14.*

## 1. What exists

| Item | Where |
|---|---|
| Dataset (GeoJSON, WGS 84 / EPSG:4326, `[lon, lat]`) | `Source Code/dashboard/src/data/aiu-campus.geojson` |
| Validator and building mapping | `backend/app/services/campus_geo_service.py` |
| Tests (15) | `backend/tests/test_campus_geo.py` |
| Map view (tab "Campus Twin") | `dashboard/src/components/physical/CampusTwinMap.jsx`, `campusGeo.js` |

No database table was added. Geometry lives in the dataset file; backend records are linked by `properties.backend_building_name`, which matches the unique `Building.name`. Building ids are not used because they differ between databases. Zones keep pointing at buildings by name as before.

## 2. Feature schema

Every feature has `id`, `geometry` (or `null`) and these properties: `kind` (`campus_reference`, `campus_boundary`, `building`), `name`, `backend_building_name` (nullable), `geometry_status`, `source_ids`, `source_date`, `confidence` (`NONE`, `LOW`, `MEDIUM`, `HIGH`), `floor_plan_refs` (list of strings, currently unused) and `notes`.

| `geometry_status` | Geometry | Required |
|---|---|---|
| `UNMAPPED` | must be `null` | confidence `NONE` |
| `APPROXIMATE` | `Point` | source, ISO date, confidence above `NONE` |
| `VERIFIED` | closed `Polygon` | source, ISO date, confidence `MEDIUM` or `HIGH` |

The validator also rejects duplicate ids, unknown source ids, a duplicate `backend_building_name`, out-of-range coordinates, open rings and any position more than 5 km from the campus reference. The map draws only `VERIFIED` polygons that pass the same checks in the browser.

## 3. Current content (verified against sources on 2026-11-15)

| Feature | Status | Basis |
|---|---|---|
| Campus reference point 30.8116875 N, 28.9298125 E | `APPROXIMATE`, confidence `LOW` | Centre of the map embed on the uniRank location page (Plus Code RW8J+JWW). Not surveyed; not a centroid. |
| Campus boundary | `UNMAPPED` | No source retrieved. |
| Service Building B16 | `UNMAPPED` | Named in the EMCO 2025 profile ("Alamein University - Service Building B16"). No coordinates. |

## 4. Source status

| Source | Result |
|---|---|
| uniRank location page | Retrieved. Gives the point above only. |
| EMCO Company Profile 2025 | Retrieved. One building name, no geometry. |
| AIU Campus Maps, `aiu.edu.eg/campus-maps/` | **Not retrieved.** The fetch was refused by the site's robots.txt policy. Needs manual review by a person. |
| AIU Gallery, `aiu.edu.eg/gallery-2/` | **Not retrieved**, same reason. Photographs and renders are not satellite imagery in any case. |

Not attempted by other means: no workaround was used for the blocked pages.

## 5. Remaining unmapped buildings

All of them. The campus boundary and Service Building B16 are in the dataset as unmapped. Every Building record in a deployment's database also shows as unmapped unless a `VERIFIED` feature names it. The demo seed's "Building A" and "Building B" are placeholder names, not confirmed AIU buildings.

## 6. How to add a verified building

1. Obtain an outline from a source you are entitled to use (the official campus map, or tracing on imagery whose licence allows derivative vector data).
2. Add a `Feature` with a closed `Polygon`, `geometry_status: "VERIFIED"`, a `source_ids` entry declared in `dataset.sources`, an ISO `source_date`, confidence `MEDIUM` or `HIGH`.
3. Set `backend_building_name` to the exact `Building.name`.
4. Run `pytest tests/test_campus_geo.py`.

## 7. Map library choice

| | Leaflet 1.9.4 (chosen) | MapLibre GL JS |
|---|---|---|
| Size added | about 48 kB gzip, lazy-loaded with the tab | several times larger, WebGL |
| Needs | raster tiles or none | WebGL; vector style/tiles for best use |
| Fit here | A few polygons and optional raster basemaps; no 3D | Better for vector tiles, rotation, 3D extrusion |

Leaflet was chosen because there is no vector tile source and the scope is a handful of footprints. MapLibre is the better choice if Phase 2B needs extruded 3D buildings or vector basemaps. Main bundle stayed at 520 kB (previously about 518 kB); the map chunk loads on demand.

## 8. Basemaps and licensing

No imagery or tiles are bundled or hard-coded. The deployer configures providers in `dashboard/.env`:

| Variable | Effect |
|---|---|
| `VITE_SATELLITE_TILE_URL`, `VITE_SATELLITE_ATTRIBUTION` | Enables the Satellite layer. Without them the option is disabled. |
| `VITE_CLEAN_TILE_URL`, `VITE_CLEAN_ATTRIBUTION` | Enables the Clean layer. |

Provider terms are the deployer's responsibility (many providers forbid use outside their SDK, caching, or resale; some require an API key or account). The attribution string is shown on the map. Without configuration the map shows a plain dark canvas. The uniRank page embeds Google Maps with its own key; that key and imagery are not used here.

Leaflet is BSD-2-Clause. Its npm audit notices were not reviewed.

## 9. Live data

The detail panel reads the existing `GET /api/rooms-intel/campus-map` (unrestricted admin only). Room count, health and occupancy are shown only when the building name matches zones there; occupancy that is missing is "Unavailable", never 0; partial coverage is shown as "n/m rooms reporting". Energy is shown as unavailable. A failed call or a non-admin user gets an explicit "Unavailable" message.

## 10. Limits

Not verified in a browser or with screenshots. No test covers the React view or the browser-side validator (there is no frontend test runner). The Python and JavaScript validators are separate copies of the same rules.

## 11. Historical master plan (read from the page image, 2026-11-15)

Source `aiu-faculties-pdf-2020`: *Faculties & Scientific Departments, Vol. 2*, October 2020, 290 pages, supplied by the project owner (SHA-256 `a76f0900...4a122cc`; not committed). Type: historical architectural master plan. **Printed page numbers are 2 less than PDF page indices**: printed p.4 (General view) is PDF p.6, printed p.6 (Master plan) is PDF p.8.

Limitations: the plan has **no scale bar and no north arrow**; it is not current satellite imagery and not surveyed GIS geometry; it shows planned facilities, none assumed built.

| File | Content |
|---|---|
| `dashboard/src/data/aiu-master-plan-inventory.json` | 23 label lines exactly as printed (source spellings kept, e.g. ACCOMODATION, HOSPITABILITY), relative arrangement, leader-line caveats, page-heading facilities |
| `dashboard/src/data/aiu-facility-matching.json` | One row per label: backend building, satellite match, confidence, status, missing evidence. All `UNVERIFIED` |

None of these contains latitude/longitude or geometry, and tests fail if one does or if historical-plan terms enter the GeoJSON. The earlier invented schematic (`aiu-master-plan-schematic.json`) was removed in Phase 2A.2. Page 4 (General view) is an unlabelled aerial rendering; it was inspected and used for nothing beyond noting a "MAIN CONFERENCE HALL" sign on a drawn building.

Reading limits: leader lines were followed on a low-resolution raster. Several labels share one leader (Law/Business; each Accommodation pair) or point into one cluster (Sciences, Postgrad, Dentistry, Medical School in the yellow cluster; Computer Science and Engineering 1; Art & Design and Engineering 2). Those splits are marked `LOW` and drawn dashed. The "facility page headings" (Administration Building, Conference Hall, Library, University Hospital, Student Entertainment) are not assumed equal to any master-plan label except the identical "UNIVERSITY HOSPITAL".

## 12. Current imagery: investigation

Nothing is configured, no tile was downloaded, and no capture date is claimed. Findings from a search on 2026-11-15 (not legal advice; read each provider's current terms before use):

| Provider | Terms and attribution | Capture date | Fit |
|---|---|---|---|
| Esri World Imagery | Sources conflict: the OSM wiki says CC BY 4.0, an undated Esri staff reply says tile access needs an ArcGIS licence and excludes commercial use. Standard credit: "Sources: Esri, Maxar, Earthstar Geographics, and the GIS User Community". | Per location, in Esri's metadata/Wayback layers; must be checked at the campus | Plausible; terms must be confirmed on the item's Terms of Use |
| Mapbox Satellite | Account token and Terms of Service; logo and text attribution required. Imagery blended from commercial providers (Maxar Vivid at zoom 8 to 18) plus NASA/USGS. | Egypt capture dates not found | Plausible with an account |
| EOX Sentinel-2 cloudless | Older years CC BY 4.0; newer years non-commercial with attribution, commercial use needs a licence. Credit includes the data year. | Yearly mosaic | 10 m pixels: too coarse for building outlines |
| Google Maps | Not researched. The uniRank page embeds it with its own key; that key is not used. | | Not evaluated |

A university graduation project is likely non-commercial, but that is the owner's call. To enable a layer, the owner opens an account with a provider, accepts its terms, checks the capture date over the campus, and sets `VITE_SATELLITE_TILE_URL` and `VITE_SATELLITE_ATTRIBUTION`. Record provider, date and licence here when done.

## 13. Campus Intelligence UI (Phase 2A.1, 2026-11-15)

The Physical workspace now has seven tabs: **Overview** (new default), **Campus Twin**, **Historical Plan**, **Rooms Grid** (the previous "Campus Map" floor/room grid, unchanged), Occupancy, Device Faults and Face ID. Opening a building from the Overview or the Twin shows a **Building profile** with eight sections: Overview, Rooms, Sensors, Devices, Occupancy, Energy, Automation events, Mapping and source.

Where the data comes from (all existing endpoints; one wrapper `api.energyCurrent` was added for `GET /api/energy/current`, no backend change): buildings, zones, rooms-intel campus map, hardware health, occupancy overview, automation summary and logs, sensors, zone devices, energy current. A failed or forbidden call renders as "Unavailable" with the API's reason; a building with no backend record shows "No backend record". Power is shown split into real and simulated; "None" is shown for real power when no real meter reading exists, never 0 W metered. SIMULATED sources are badged.

Campus Twin: collapsible building list (grouped by mapping status, because no verified category data exists), search, floating zoom, fit and layers controls, legend, a right-hand detail panel, and a designed "No basemap configured" state when no licensed provider is set. The approximate reference point has a dashed ring of fixed screen size meaning "accuracy unknown", not a distance. Footprints are drawn only for VERIFIED polygons (none exist).

Historical Plan: superseded by section 14.

Verification status: see the Phase 2A.1 report. Browser rendering was **not** verified in a real browser (none can run in the build environment); behaviour was tested in jsdom against a mocked API and layout previews were rendered with a non-browser engine.

## 14. Phase 2A.2: real basemap and original plan image (2026-11-15)

**Why the map was blank:** no basemap provider was configured, so Leaflet drew only the CSS grid behind an empty layer.

**Campus Twin basemap.** Default is OpenStreetMap standard raster tiles (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`, the URL the OSM tile usage policy specifies), with the required "© OpenStreetMap contributors" attribution and a "Report a map issue" link. It is a development/evaluation default only: it is street cartography, **not satellite imagery**, and heavy or production use needs a provider or self-hosted tiles under the tile policy. No prefetching or bulk download is done. Set `VITE_DISABLE_OSM=true` to turn it off. Satellite and Clean layers remain separate, optional, licensed-provider settings; none is configured.

States: loading chip, partial-failure chip, and a total-failure card with Retry and "Use plain grid". Leaflet size is re-validated by a ResizeObserver, window resize and fullscreen changes (covers tab switches). A fullscreen button was added. The reference point is still the only geometry, shown with a fixed-pixel dashed uncertainty ring (not to scale) and the caption "Approximate reference only". No building outline was added.

**Historical Plan.** The original page image (printed p.6 / PDF p.8, 1140x709 px) is displayed in a zoom/pan viewer (buttons, wheel, drag, keyboard) with 23 numbered pins placed beside the printed labels, a searchable directory grouped into five functional groups, and association confidence per label (leader, shared leader, cluster, uncertain). Pin positions (`image_xy_pct`) are percentages of the image, never coordinates. The disclaimer "HISTORICAL MASTER PLAN — NOT GEOGRAPHICALLY VERIFIED" stays visible.

**The image is not committed.** The repo is public and redistribution rights are unconfirmed, so `dashboard/public/master-plan/` is git-ignored; a test checks it is untracked. To enable the viewer, place `aiu-master-plan-p6.jpg` (sha256 in the inventory `image` block) there. Without it the tab shows an "image not installed" state and the directory only.

**Verification.** Python tests, lint and production build were run. UI behaviour was tested in jsdom against mocked APIs, and layout previews came from a non-browser renderer. **Not verified in a real browser:** actual OSM tile loading, Leaflet fullscreen, responsive layout, pixel-level pin placement.
